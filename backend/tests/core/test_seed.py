"""The demo seed is complete and idempotent."""

from __future__ import annotations

from sqlalchemy import func, select

from app.db.models import Agent, Contact, KbChunk, PhoneNumber
from app.db.session import org_session
from app.seed import seed


async def test_seed_twice_adds_nothing_new(db) -> None:
    org_id = await seed()
    assert await seed() == org_id
    async with org_session(org_id) as s:
        assert await s.scalar(select(func.count()).select_from(Agent)) == 4
        assert await s.scalar(select(func.count()).select_from(Contact)) == 3
        assert await s.scalar(select(func.count()).select_from(PhoneNumber)) == 1
        assert await s.scalar(select(func.count()).select_from(KbChunk)) >= 1
        live = await s.scalar(select(Agent).where(Agent.template == "booking"))
        assert live.status == "live" and live.published_version == 1
