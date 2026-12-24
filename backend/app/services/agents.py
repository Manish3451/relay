"""Agents: draft → publish → versions. A call always runs a frozen version, so editing the draft can never
change a call that is already on the line; rollback copies an old version back into the draft."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.templates import TEMPLATES, spec_for
from app.api.deps import RequestContext
from app.core.errors import AppError, not_found
from app.db.models import Agent, AgentVersion, Org
from app.repositories import agents as repo
from app.repositories.base import get_in_org
from app.schemas.agent_spec import AgentSpec
from app.schemas.agents import AgentCreate, AgentOut, AgentPatch, AgentSummary


def _changed(agent: Agent, latest: AgentVersion | None) -> bool:
    return latest is None or AgentSpec.model_validate(latest.spec) != AgentSpec.model_validate(agent.draft)


def to_out(agent: Agent, latest: AgentVersion | None) -> AgentOut:
    return AgentOut(id=agent.id, name=agent.name, template=agent.template, status=agent.status,
                    published_version=agent.published_version, draft=AgentSpec.model_validate(agent.draft),
                    draft_changed=_changed(agent, latest), created_at=agent.created_at, updated_at=agent.updated_at)


async def summaries(session: AsyncSession, org_id: uuid.UUID) -> list[AgentSummary]:
    agents = await repo.list_agents(session, org_id)
    latest = await repo.latest_versions(session, org_id)
    numbers = await repo.numbers_by_agent(session, org_id)
    counts = await repo.call_counts_7d(session, org_id)
    return [AgentSummary(id=a.id, name=a.name, template=a.template, status=a.status,
                         published_version=a.published_version, draft_changed=_changed(a, latest.get(a.id)),
                         number=numbers.get(a.id), calls_7d=counts.get(a.id, (0, 0))[0],
                         booked_7d=counts.get(a.id, (0, 0))[1], updated_at=a.updated_at) for a in agents]


async def get(session: AsyncSession, org_id: uuid.UUID, agent_id: uuid.UUID) -> Agent:
    return await get_in_org(session, Agent, org_id, agent_id, "Agent")


async def detail(session: AsyncSession, org_id: uuid.UUID, agent_id: uuid.UUID) -> AgentOut:
    agent = await get(session, org_id, agent_id)
    latest = await repo.version(session, agent.id, agent.published_version) if agent.published_version else None
    return to_out(agent, latest)


async def create(session: AsyncSession, org_id: uuid.UUID, body: AgentCreate) -> AgentOut:
    if body.spec is None:
        org = await session.get(Org, org_id)
        spec = spec_for(body.template, business_name=org.name if org else "")
    else:
        spec = body.spec
    agent = Agent(org_id=org_id, name=body.name, template=body.template, status="draft",
                  draft=spec.model_dump(mode="json"))
    session.add(agent)
    await session.flush()
    await session.refresh(agent)
    return to_out(agent, None)


async def update(session: AsyncSession, org_id: uuid.UUID, agent_id: uuid.UUID, body: AgentPatch) -> AgentOut:
    agent = await get(session, org_id, agent_id)
    if body.name is not None:
        agent.name = body.name
    if body.draft is not None:
        agent.draft = body.draft.model_dump(mode="json")
    if body.status is not None:
        if body.status == "live" and agent.published_version is None:
            raise AppError("conflict", "Publish the agent before putting it live.", status=409)
        agent.status = body.status
    await session.flush()
    await session.refresh(agent)
    return await detail(session, org_id, agent_id)


async def publish(session: AsyncSession, ctx: RequestContext, agent_id: uuid.UUID, note: str) -> AgentVersion:
    agent = await get(session, ctx.org_id, agent_id)
    AgentSpec.model_validate(agent.draft)  # a draft written by an older app version must still be valid
    number = (agent.published_version or 0) + 1
    version = AgentVersion(org_id=ctx.org_id, agent_id=agent.id, version=number, spec=agent.draft, note=note,
                           published_by=ctx.user_id)
    session.add(version)
    agent.published_version = number
    agent.status = "live"
    await session.flush()
    await session.refresh(version)
    return version


async def versions(session: AsyncSession, org_id: uuid.UUID, agent_id: uuid.UUID) -> list[AgentVersion]:
    await get(session, org_id, agent_id)
    return await repo.versions(session, agent_id)


async def get_version(session: AsyncSession, org_id: uuid.UUID, agent_id: uuid.UUID, number: int) -> AgentVersion:
    await get(session, org_id, agent_id)
    v = await repo.version(session, agent_id, number)
    if v is None:
        raise not_found("Version")
    return v


async def rollback(session: AsyncSession, org_id: uuid.UUID, agent_id: uuid.UUID, number: int) -> AgentOut:
    v = await get_version(session, org_id, agent_id, number)
    agent = await get(session, org_id, agent_id)
    agent.draft = v.spec
    await session.flush()
    return await detail(session, org_id, agent_id)


async def delete(session: AsyncSession, org_id: uuid.UUID, agent_id: uuid.UUID) -> None:
    await session.delete(await get(session, org_id, agent_id))


def templates() -> list[dict]:
    return [{"template": t.template, "name": t.name, "description": t.description, "spec": t.spec}
            for t in TEMPLATES.values()]
