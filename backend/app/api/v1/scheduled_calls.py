"""One-off scheduled calls ("call Dana Friday 10 AM"), and the attempts made for each."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query, Response
from sqlalchemy import func, select

from app.api.deps import Ctx, Db, require_role
from app.core.errors import AppError, not_found
from app.db.models import CallAttempt, Contact, ScheduledCall
from app.scheduler.schemas import AttemptOut, ScheduledCallCreate, ScheduledCallOut, ScheduledCallPatch
from app.scheduler.service import (
    OPEN,
    create_scheduled,
    fit_calling_hours,
    scheduled_one,
    scheduled_out,
    scheduled_query,
)
from app.schemas.common import Page

router = APIRouter(prefix="/v1/scheduled-calls", tags=["outbound"])


@router.get("", response_model=Page[ScheduledCallOut])
async def list_scheduled(ctx: Ctx, db: Db, status: str | None = None, source: str | None = None,
                         start: Annotated[datetime | None, Query(alias="from")] = None,
                         end: Annotated[datetime | None, Query(alias="to")] = None,
                         limit: Annotated[int, Query(ge=1, le=500)] = 100,
                         offset: Annotated[int, Query(ge=0)] = 0) -> Page[ScheduledCallOut]:
    filters = [ScheduledCall.org_id == ctx.org_id]
    if status:
        filters.append(ScheduledCall.status.in_(status.split(",")))
    if source:
        filters.append(ScheduledCall.source == source)
    if start:
        filters.append(ScheduledCall.due_at >= start)
    if end:
        filters.append(ScheduledCall.due_at < end)
    total = await db.scalar(select(func.count()).select_from(ScheduledCall).where(*filters))
    rows = await db.execute(scheduled_query().where(*filters).order_by(ScheduledCall.due_at)
                            .limit(limit).offset(offset))
    return Page(items=[scheduled_out(r) for r in rows], total=total or 0)


@router.post("", response_model=ScheduledCallOut, status_code=201, dependencies=[require_role("member")])
async def create(body: ScheduledCallCreate, ctx: Ctx, db: Db) -> ScheduledCallOut:
    sc = await create_scheduled(db, ctx.org_id, ctx.user_id, body.agent_id, body.contact_id, body.due_at,
                                body.purpose, body.max_attempts, move=body.next_allowed)
    return await scheduled_one(db, sc.id)


async def _open(db, sc_id: uuid.UUID) -> ScheduledCall:
    sc = await db.get(ScheduledCall, sc_id, with_for_update=True)
    if sc is None:
        raise not_found("scheduled call")
    if sc.status not in OPEN:
        raise AppError("conflict", f"This call is already {sc.status}.", status=409)
    return sc


@router.patch("/{sc_id}", response_model=ScheduledCallOut, dependencies=[require_role("member")])
async def update(sc_id: uuid.UUID, body: ScheduledCallPatch, ctx: Ctx, db: Db) -> ScheduledCallOut:
    sc = await _open(db, sc_id)
    if body.status == "cancelled":
        sc.status = "cancelled"
    elif body.due_at:
        contact = await db.get(Contact, sc.contact_id)
        sc.due_at = await fit_calling_hours(db, ctx.org_id, contact, max(body.due_at, datetime.now(UTC)), False)
        sc.status = "scheduled"
    await db.flush()
    return await scheduled_one(db, sc.id)


@router.delete("/{sc_id}", status_code=204, dependencies=[require_role("member")])
async def cancel(sc_id: uuid.UUID, ctx: Ctx, db: Db) -> Response:
    (await _open(db, sc_id)).status = "cancelled"
    return Response(status_code=204)


@router.get("/{sc_id}/attempts", response_model=list[AttemptOut])
async def attempts(sc_id: uuid.UUID, ctx: Ctx, db: Db) -> list[CallAttempt]:
    if await db.get(ScheduledCall, sc_id) is None:
        raise not_found("scheduled call")
    return list(await db.scalars(select(CallAttempt).where(CallAttempt.scheduled_call_id == sc_id)
                                 .order_by(CallAttempt.attempt_no)))
