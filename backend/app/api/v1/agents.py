"""Agents: list, create from a template, edit the draft, publish, versions, rollback."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Response

from app.api.deps import Ctx, Db, require_role
from app.db.models import AgentVersion
from app.schemas.agents import (
    AgentCreate,
    AgentOut,
    AgentPatch,
    AgentSummary,
    AgentVersionDetail,
    AgentVersionOut,
    PublishIn,
    TemplateOut,
)
from app.services import agents as service

router = APIRouter(prefix="/v1/agents", tags=["agents"])


@router.get("", response_model=list[AgentSummary])
async def list_agents(ctx: Ctx, db: Db) -> list[AgentSummary]:
    return await service.summaries(db, ctx.org_id)


@router.get("/templates", response_model=list[TemplateOut])
async def templates() -> list[dict]:
    return service.templates()


@router.post("", response_model=AgentOut, status_code=201, dependencies=[require_role("member")])
async def create(body: AgentCreate, ctx: Ctx, db: Db) -> AgentOut:
    return await service.create(db, ctx.org_id, body)


@router.get("/{agent_id}", response_model=AgentOut)
async def get(agent_id: uuid.UUID, ctx: Ctx, db: Db) -> AgentOut:
    return await service.detail(db, ctx.org_id, agent_id)


@router.patch("/{agent_id}", response_model=AgentOut, dependencies=[require_role("member")])
async def patch(agent_id: uuid.UUID, body: AgentPatch, ctx: Ctx, db: Db) -> AgentOut:
    return await service.update(db, ctx.org_id, agent_id, body)


@router.delete("/{agent_id}", status_code=204, dependencies=[require_role("admin")])
async def delete(agent_id: uuid.UUID, ctx: Ctx, db: Db) -> Response:
    await service.delete(db, ctx.org_id, agent_id)
    return Response(status_code=204)


@router.post("/{agent_id}/publish", response_model=AgentVersionOut, dependencies=[require_role("member")])
async def publish(agent_id: uuid.UUID, body: PublishIn, ctx: Ctx, db: Db) -> AgentVersion:
    return await service.publish(db, ctx, agent_id, body.note)


@router.get("/{agent_id}/versions", response_model=list[AgentVersionOut])
async def versions(agent_id: uuid.UUID, ctx: Ctx, db: Db) -> list[AgentVersion]:
    return await service.versions(db, ctx.org_id, agent_id)


@router.get("/{agent_id}/versions/{version}", response_model=AgentVersionDetail)
async def version(agent_id: uuid.UUID, version: int, ctx: Ctx, db: Db) -> AgentVersion:
    return await service.get_version(db, ctx.org_id, agent_id, version)


@router.post("/{agent_id}/rollback/{version}", response_model=AgentOut, dependencies=[require_role("member")])
async def rollback(agent_id: uuid.UUID, version: int, ctx: Ctx, db: Db) -> AgentOut:
    return await service.rollback(db, ctx.org_id, agent_id, version)
