"""Calls: the list and one call's trace. Listed AFTER the voice routers (see app/api/routers.py), because
/v1/calls/ringing and /v1/calls/outbound are fixed paths that /v1/calls/{call_id} would otherwise swallow."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import Ctx, Db, Limit, Offset
from app.schemas.calls import CallDetail, CallSummary
from app.schemas.common import Page
from app.services import calls as service

router = APIRouter(prefix="/v1/calls", tags=["calls"])


@router.get("", response_model=Page[CallSummary])
async def list_calls(ctx: Ctx, db: Db, direction: str | None = None, outcome: str | None = None,
                     agent_id: uuid.UUID | None = None, q: str | None = None,
                     start: Annotated[datetime | None, Query(alias="from")] = None,
                     end: Annotated[datetime | None, Query(alias="to")] = None,
                     limit: Limit = 50, offset: Offset = 0) -> dict:
    items, total = await service.list_calls(db, ctx.org_id, limit, offset, direction=direction, outcome=outcome,
                                            agent_id=agent_id, q=q, start=start, end=end)
    return {"items": items, "total": total}


@router.get("/{call_id}", response_model=CallDetail)
async def get(call_id: uuid.UUID, ctx: Ctx, db: Db) -> CallDetail:
    return await service.detail(db, ctx.org_id, call_id)
