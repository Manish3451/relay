"""Creating an org, and the user's view of their orgs.

A new org starts ready to take a booking: calendar settings with ordinary business hours, one service and one
resource. Without them the very first test call would have nothing to offer.
"""

from __future__ import annotations

import re
import secrets
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.port import AuthUser
from app.calendar.defaults import default_settings
from app.db.models import CalendarSettings, Invite, Membership, Org, Resource, Service, User
from app.db.session import system_session


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:48]
    return slug or "org"


async def _unique_slug(session: AsyncSession, name: str) -> str:
    base = slugify(name)
    slug = base
    while await session.scalar(select(Org.id).where(Org.slug == slug)):
        slug = f"{base}-{secrets.token_hex(3)}"
    return slug


async def upsert_user(session: AsyncSession, user: AuthUser) -> None:
    """The users row mirrors the login provider's user; written whenever someone joins an org."""
    stmt = insert(User).values(id=user.id, email=user.email, name=user.name)
    await session.execute(stmt.on_conflict_do_update(index_elements=[User.id], set_={"email": stmt.excluded.email}))


async def create_org(user: AuthUser, name: str, time_zone: str) -> Org:
    """New org + owner membership + a calendar that can take a booking right away."""
    async with system_session() as s:
        await upsert_user(s, user)
        org = Org(name=name, slug=await _unique_slug(s, name), time_zone=time_zone)
        s.add(org)
        await s.flush()
        s.add_all([
            Membership(org_id=org.id, user_id=user.id, role="owner"),
            CalendarSettings(org_id=org.id, **default_settings(time_zone)),
            Service(org_id=org.id, name="General appointment", duration_minutes=30),
            Resource(org_id=org.id, name="Front desk", kind="person"),
        ])
        await s.flush()
        return org


async def accept_invites(user: AuthUser) -> None:
    """Invites sent to this email become memberships the first time the person signs in."""
    if not user.email:
        return
    async with system_session() as s:
        invites = (await s.scalars(select(Invite).where(Invite.email == user.email,
                                                        Invite.accepted_at.is_(None)))).all()
        if invites:
            await upsert_user(s, user)
        for inv in invites:
            exists = await s.scalar(select(Membership.id).where(Membership.org_id == inv.org_id,
                                                                 Membership.user_id == user.id))
            if not exists:
                s.add(Membership(org_id=inv.org_id, user_id=user.id, role=inv.role))
            inv.accepted_at = datetime.now(UTC)


async def memberships_of(user_id: uuid.UUID) -> list[tuple[Org, str]]:
    async with system_session() as s:
        rows = (await s.execute(select(Org, Membership.role).join(Membership, Membership.org_id == Org.id)
                                .where(Membership.user_id == user_id).order_by(Membership.created_at))).all()
        return [(o, r) for o, r in rows]


async def user_row(user_id: uuid.UUID) -> User | None:
    async with system_session() as s:
        return await s.get(User, user_id)
