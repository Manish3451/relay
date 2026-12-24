"""Integrations: list every provider with its status; switch one on or off (admin)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api.deps import Ctx, Db, require_role
from app.services import integrations as service

router = APIRouter(prefix="/v1/integrations", tags=["integrations"])


class IntegrationOut(BaseModel):
    kind: str
    name: str
    category: str
    enabled: bool
    status: str
    configured: bool
    paid: bool
    config: dict[str, Any]
    last_error: str | None
    description: str
    needs: list[str]


class IntegrationPut(BaseModel):
    enabled: bool
    config: dict[str, Any] = Field(default_factory=dict)


class TestResult(BaseModel):
    ok: bool
    message: str


@router.get("", response_model=list[IntegrationOut])
async def list_integrations(ctx: Ctx, db: Db) -> list[dict[str, Any]]:
    return await service.list_all(db, ctx.org_id)


@router.put("/{kind}", response_model=IntegrationOut, dependencies=[require_role("admin")])
async def put(kind: str, body: IntegrationPut, ctx: Ctx, db: Db) -> dict[str, Any]:
    return await service.put(db, ctx.org_id, kind, body.enabled, body.config)


@router.post("/{kind}/test", response_model=TestResult, dependencies=[require_role("admin")])
async def test(kind: str) -> dict[str, Any]:
    return service.test(kind)
