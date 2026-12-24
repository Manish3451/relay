"""Call someone now. It becomes a scheduled call due immediately, so the compliance guard and the retry policy of
the scheduler apply exactly as for any other outbound call (a DNC contact ends "blocked: DNC")."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter

from app.api.deps import Ctx, Db, require_role
from app.scheduler.schemas import OutboundNow, ScheduledCallOut
from app.scheduler.service import create_scheduled, scheduled_one

router = APIRouter(prefix="/v1/calls", tags=["outbound"])


@router.post("/outbound", response_model=ScheduledCallOut, status_code=201, dependencies=[require_role("member")])
async def call_now(body: OutboundNow, ctx: Ctx, db: Db) -> ScheduledCallOut:
    sc = await create_scheduled(db, ctx.org_id, ctx.user_id, body.agent_id, body.contact_id, datetime.now(UTC),
                                body.purpose, max_attempts=1, source="one_off", move=True)
    return await scheduled_one(db, sc.id)
