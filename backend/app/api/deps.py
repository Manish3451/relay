"""FastAPI dependencies: who is asking, for which org, with which role, and a database session for that org.

    Authorization: Bearer <token>            X-Org-Id: <uuid> (optional)
            │
            ├ rk_live_...  ──► api_keys (sha256) ──► org of the key, role admin
            └ JWT / dev    ──► AuthVerifier ──► AuthUser (users row: written when they join an org)
                                                    └► memberships ──► org (X-Org-Id, or the first one) + role
            ▼
    RequestContext(user_id, email, org_id, role) ──► Db = org_session(org_id): RLS applies to every query

Viewers may only read: any other method is refused here, once, instead of in every route.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import Depends, Query, Request
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.api_keys import hash_key, looks_like_key
from app.auth.port import AuthUser
from app.auth.provider import get_verifier
from app.core.errors import AppError
from app.db.models import ApiKey, Membership
from app.db.session import org_session, system_session

Role = Literal["owner", "admin", "member", "viewer"]
ROLE_RANK: dict[str, int] = {"viewer": 0, "member": 1, "admin": 2, "owner": 3}
READ_METHODS = {"GET", "HEAD", "OPTIONS"}


@dataclass(frozen=True)
class RequestContext:
    """Who is asking, for which org."""

    user_id: uuid.UUID | None  # None for API-key calls
    email: str
    org_id: uuid.UUID
    role: Role


def bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    return token.strip() if scheme.lower() == "bearer" and token.strip() else None


async def authenticate(token: str | None) -> AuthUser:
    """A logged-in user from a token, or 401. Also used by the WebSocket and SSE routes (token in the URL)."""
    user = await asyncio.to_thread(get_verifier().verify, token)
    if user is None:
        raise AppError("unauthorized", "Please log in again.", status=401)
    return user


async def current_user(request: Request) -> AuthUser:
    token = bearer_token(request)
    if looks_like_key(token):
        raise AppError("forbidden", "This endpoint needs a user login, not an API key.", status=403)
    return await authenticate(token)


async def _context_from_api_key(token: str) -> RequestContext:
    async with system_session() as s:
        key = await s.scalar(select(ApiKey).where(ApiKey.key_hash == hash_key(token), ApiKey.revoked_at.is_(None)))
        if key is None:
            raise AppError("unauthorized", "Unknown or revoked API key.", status=401)
        await s.execute(update(ApiKey).where(ApiKey.id == key.id).values(last_used_at=datetime.now(UTC)))
        return RequestContext(user_id=None, email=f"api-key:{key.prefix}", org_id=key.org_id, role="admin")


async def context_for(token: str | None, org_header: str | None) -> RequestContext:
    """The RequestContext for a token + optional org id. Shared by HTTP, WebSocket and SSE auth."""
    if looks_like_key(token):
        assert token is not None
        return await _context_from_api_key(token)
    user = await authenticate(token)
    wanted: uuid.UUID | None = None
    if org_header:
        try:
            wanted = uuid.UUID(org_header)
        except ValueError as exc:
            raise AppError("invalid", "X-Org-Id is not a valid id.", status=422) from exc
    async with system_session() as s:
        query = select(Membership).where(Membership.user_id == user.id).order_by(Membership.created_at)
        if wanted:
            query = query.where(Membership.org_id == wanted)
        membership = await s.scalar(query.limit(1))
    if membership is None:
        if wanted:
            raise AppError("forbidden", "You are not a member of that organisation.", status=403)
        raise AppError("no_org", "Create or join an organisation first.", status=403)
    return RequestContext(user_id=user.id, email=user.email, org_id=membership.org_id,
                          role=membership.role)  # type: ignore[arg-type]


async def request_context(request: Request) -> RequestContext:
    ctx = await context_for(bearer_token(request), request.headers.get("x-org-id"))
    if ctx.role == "viewer" and request.method not in READ_METHODS:
        raise AppError("forbidden", "Viewers can only read.", status=403)
    return ctx


async def query_context(access_token: str | None, org_id: str | None) -> RequestContext:
    """For WebSocket / SSE, where the browser cannot send headers: ?access_token=...&org_id=..."""
    return await context_for(access_token, org_id)


def require_role(min_role: Role) -> Any:
    """Use as `dependencies=[require_role("admin")]` on a route or router."""

    async def check(ctx: Annotated[RequestContext, Depends(request_context)]) -> RequestContext:
        if ROLE_RANK[ctx.role] < ROLE_RANK[min_role]:
            raise AppError("forbidden", f"This needs the {min_role} role or higher.", status=403)
        return ctx

    return Depends(check)


async def org_db(ctx: Annotated[RequestContext, Depends(request_context)]) -> AsyncIterator[AsyncSession]:
    """One transaction per request, scoped to the org; committed before the response is sent (scope=function),
    so a constraint that fails at commit becomes an error response, never a false 200."""
    async with org_session(ctx.org_id) as session:
        yield session


CurrentUser = Annotated[AuthUser, Depends(current_user)]
Ctx = Annotated[RequestContext, Depends(request_context)]
Db = Annotated[AsyncSession, Depends(org_db, scope="function")]

# Paging parameters shared by every list endpoint: ?limit=50&offset=0
Limit = Annotated[int, Query(ge=1, le=500)]
Offset = Annotated[int, Query(ge=0)]
