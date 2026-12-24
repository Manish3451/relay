"""API keys for the public API. The full key is returned once, at creation; afterwards only its prefix."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import Ctx, Db, require_role
from app.auth.api_keys import new_key
from app.db.models import ApiKey
from app.repositories.base import get_in_org
from app.schemas.common import Out

router = APIRouter(prefix="/v1/api-keys", tags=["api keys"], dependencies=[require_role("admin")])


class ApiKeyOut(Out):
    id: uuid.UUID
    name: str
    prefix: str
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None


class ApiKeyCreated(ApiKeyOut):
    key: str


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


@router.get("", response_model=list[ApiKeyOut])
async def list_keys(ctx: Ctx, db: Db) -> list[ApiKey]:
    return list((await db.scalars(select(ApiKey).where(ApiKey.org_id == ctx.org_id)
                                  .order_by(ApiKey.created_at.desc()))).all())


@router.post("", response_model=ApiKeyCreated, status_code=201)
async def create(body: ApiKeyCreate, ctx: Ctx, db: Db) -> ApiKeyCreated:
    key, prefix, digest = new_key()
    row = ApiKey(org_id=ctx.org_id, name=body.name, prefix=prefix, key_hash=digest, created_by=ctx.user_id)
    db.add(row)
    await db.flush()
    await db.refresh(row)
    return ApiKeyCreated(**ApiKeyOut.model_validate(row).model_dump(), key=key)


@router.delete("/{key_id}", status_code=204)
async def revoke(key_id: uuid.UUID, ctx: Ctx, db: Db) -> Response:
    row = await get_in_org(db, ApiKey, ctx.org_id, key_id, "API key")
    row.revoked_at = row.revoked_at or datetime.now(UTC)
    return Response(status_code=204)
