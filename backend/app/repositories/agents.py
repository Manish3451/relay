"""Agent queries."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Agent, AgentVersion, Call, PhoneNumber


async def list_agents(session: AsyncSession, org_id: uuid.UUID) -> list[Agent]:
    return list((await session.scalars(select(Agent).where(Agent.org_id == org_id)
                                       .order_by(Agent.created_at))).all())


async def latest_versions(session: AsyncSession, org_id: uuid.UUID) -> dict[uuid.UUID, AgentVersion]:
    """The newest published version of every agent in the org."""
    newest = (select(AgentVersion.agent_id, func.max(AgentVersion.version).label("v"))
              .where(AgentVersion.org_id == org_id).group_by(AgentVersion.agent_id).subquery())
    rows = await session.scalars(select(AgentVersion).join(
        newest, (AgentVersion.agent_id == newest.c.agent_id) & (AgentVersion.version == newest.c.v)))
    return {v.agent_id: v for v in rows}


async def version(session: AsyncSession, agent_id: uuid.UUID, number: int) -> AgentVersion | None:
    return await session.scalar(select(AgentVersion).where(AgentVersion.agent_id == agent_id,
                                                           AgentVersion.version == number))


async def versions(session: AsyncSession, agent_id: uuid.UUID) -> list[AgentVersion]:
    return list((await session.scalars(select(AgentVersion).where(AgentVersion.agent_id == agent_id)
                                       .order_by(AgentVersion.version.desc()))).all())


async def numbers_by_agent(session: AsyncSession, org_id: uuid.UUID) -> dict[uuid.UUID, str]:
    rows = await session.execute(select(PhoneNumber.agent_id, PhoneNumber.e164)
                                 .where(PhoneNumber.org_id == org_id, PhoneNumber.agent_id.is_not(None),
                                        PhoneNumber.status == "active").order_by(PhoneNumber.created_at))
    out: dict[uuid.UUID, str] = {}
    for agent_id, e164 in rows.all():
        out.setdefault(agent_id, e164)
    return out


async def call_counts_7d(session: AsyncSession, org_id: uuid.UUID) -> dict[uuid.UUID, tuple[int, int]]:
    """agent id → (calls, booked) over the last 7 days (browser test calls included: they are real calls)."""
    since = datetime.now(UTC) - timedelta(days=7)
    rows = await session.execute(
        select(Call.agent_id, func.count(), func.count().filter(Call.outcome == "booked"))
        .where(Call.org_id == org_id, Call.started_at >= since, Call.agent_id.is_not(None))
        .group_by(Call.agent_id))
    return {a: (int(c), int(b)) for a, c, b in rows.all()}
