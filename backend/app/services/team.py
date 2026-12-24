"""Who is in the org, invites, and role changes. The one rule that matters: an org always keeps an owner."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import ROLE_RANK, RequestContext
from app.core.errors import AppError, not_found
from app.db.models import Invite, Membership, User


async def members(session: AsyncSession, org_id: uuid.UUID) -> list[tuple[Membership, User]]:
    rows = await session.execute(select(Membership, User).join(User, User.id == Membership.user_id)
                                 .where(Membership.org_id == org_id).order_by(Membership.created_at))
    return [(m, u) for m, u in rows.all()]


async def pending_invites(session: AsyncSession, org_id: uuid.UUID) -> list[Invite]:
    return list((await session.scalars(select(Invite).where(Invite.org_id == org_id, Invite.accepted_at.is_(None))
                                       .order_by(Invite.created_at))).all())


async def invite(session: AsyncSession, ctx: RequestContext, email: str, role: str) -> Invite:
    email = email.lower()
    already = await session.scalar(select(Membership.id).join(User, User.id == Membership.user_id)
                                   .where(Membership.org_id == ctx.org_id, User.email == email))
    if already:
        raise AppError("conflict", "That person is already in the team.", status=409)
    inv = await session.scalar(select(Invite).where(Invite.org_id == ctx.org_id, Invite.email == email))
    if inv is None:
        inv = Invite(org_id=ctx.org_id, email=email, role=role, invited_by=ctx.user_id)
        session.add(inv)
    else:
        inv.role, inv.accepted_at = role, None
    await session.flush()
    return inv


async def delete_invite(session: AsyncSession, org_id: uuid.UUID, invite_id: uuid.UUID) -> None:
    inv = await session.scalar(select(Invite).where(Invite.id == invite_id, Invite.org_id == org_id))
    if inv is None:
        raise not_found("Invite")
    await session.delete(inv)


async def _membership(session: AsyncSession, org_id: uuid.UUID, user_id: uuid.UUID) -> Membership:
    m = await session.scalar(select(Membership).where(Membership.org_id == org_id, Membership.user_id == user_id))
    if m is None:
        raise not_found("Member")
    return m


async def _owners(session: AsyncSession, org_id: uuid.UUID) -> int:
    return await session.scalar(select(func.count()).where(Membership.org_id == org_id,
                                                           Membership.role == "owner")) or 0


async def set_role(session: AsyncSession, ctx: RequestContext, user_id: uuid.UUID, role: str) -> Membership:
    m = await _membership(session, ctx.org_id, user_id)
    if m.role == "owner" and role != "owner" and await _owners(session, ctx.org_id) <= 1:
        raise AppError("conflict", "The org needs at least one owner.", status=409)
    m.role = role
    await session.flush()
    return m


async def remove(session: AsyncSession, ctx: RequestContext, user_id: uuid.UUID) -> None:
    m = await _membership(session, ctx.org_id, user_id)
    if ROLE_RANK[m.role] > ROLE_RANK[ctx.role]:
        raise AppError("forbidden", "You cannot remove someone with a higher role.", status=403)
    if m.role == "owner" and await _owners(session, ctx.org_id) <= 1:
        raise AppError("conflict", "The org needs at least one owner.", status=409)
    await session.delete(m)
