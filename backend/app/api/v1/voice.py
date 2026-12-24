"""Starting calls from the dashboard: a test call to an agent, and the pretend phone for outbound calls.

    POST /v1/agents/{id}/test-call          → a calls row (ringing) + a 2-minute ticket for WS /ws/call/<ticket>
    GET  /v1/calls/ringing                  → outbound tries ringing on the pretend phone (BrowserDialer)
    POST /v1/calls/ringing/{attempt}/answer → the same kind of ticket, for an OUTBOUND call to that contact
    POST /v1/calls/ringing/{attempt}/decline→ counts as busy: the scheduler retries later
"""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Response
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import Ctx, Db
from app.core.config import get_settings
from app.core.errors import not_found
from app.db.models import CallAttempt
from app.scheduler.outcomes import answer_attempt, decline_attempt, ringing_calls
from app.voice import tokens
from app.voice.recorder import DbRecorder
from app.voice.setup import CallSpec, load_agent

router = APIRouter(tags=["voice"])


class TestCallIn(BaseModel):
    use_draft: bool = True


class CallTicket(BaseModel):
    call_id: uuid.UUID
    ws_url: str
    expires_in: int


class RingingOut(BaseModel):
    attempt_id: uuid.UUID
    scheduled_call_id: uuid.UUID
    contact_name: str
    to_number: str
    agent_name: str
    purpose: str
    ring_expires_at: datetime | None


class RingingList(BaseModel):
    items: list[RingingOut]


def _ticket(call: CallSpec) -> CallTicket:
    token = tokens.sign(call.to_claims(), get_settings())
    return CallTicket(call_id=call.call_id, ws_url=f"/ws/call/{token}", expires_in=tokens.TTL_S)


@router.post("/v1/agents/{agent_id}/test-call", response_model=CallTicket)
async def test_call(agent_id: uuid.UUID, ctx: Ctx, body: TestCallIn | None = None) -> CallTicket:
    use_draft = body.use_draft if body else True
    _, version = await load_agent(ctx.org_id, agent_id, use_draft)
    call_id = await DbRecorder.create_call(org_id=ctx.org_id, agent_id=agent_id, agent_version=version,
                                           direction="inbound", channel="browser", is_test=True)
    return _ticket(CallSpec(org_id=ctx.org_id, call_id=call_id, agent_id=agent_id, agent_version=version))


@router.get("/v1/calls/ringing", response_model=RingingList)
async def ringing(ctx: Ctx, db: Db) -> RingingList:
    rows = await ringing_calls(db)
    return RingingList(items=[RingingOut(attempt_id=r.attempt_id, scheduled_call_id=r.scheduled_call_id,
                                         contact_name=r.contact_name, to_number=r.to_number, agent_name=r.agent_name,
                                         purpose=r.purpose, ring_expires_at=r.ring_expires_at) for r in rows])


async def _own_attempt(db: Db, attempt_id: uuid.UUID) -> None:
    """404 unless the attempt belongs to the caller's org (RLS: another org's row is simply not found)."""
    found = await db.scalar(select(CallAttempt.id).where(CallAttempt.id == attempt_id))
    if found is None:
        raise not_found("ringing call")


@router.post("/v1/calls/ringing/{attempt_id}/answer", response_model=CallTicket)
async def answer(attempt_id: uuid.UUID, ctx: Ctx, db: Db) -> CallTicket:
    await _own_attempt(db, attempt_id)
    ring = await answer_attempt(attempt_id)
    _, version = await load_agent(ring.org_id, ring.agent_id, use_draft=False)
    call_id = await DbRecorder.create_call(org_id=ring.org_id, agent_id=ring.agent_id, agent_version=version,
                                           direction="outbound", channel="browser", to_number=ring.to_number,
                                           contact_id=ring.contact_id, scheduled_call_id=ring.scheduled_call_id)
    return _ticket(CallSpec(org_id=ring.org_id, call_id=call_id, agent_id=ring.agent_id, agent_version=version,
                            direction="outbound", contact_id=ring.contact_id, caller_number=ring.to_number,
                            purpose=ring.purpose, attempt_id=ring.attempt_id))


@router.post("/v1/calls/ringing/{attempt_id}/decline", status_code=204)
async def decline(attempt_id: uuid.UUID, ctx: Ctx, db: Db) -> Response:
    await _own_attempt(db, attempt_id)
    await decline_attempt(attempt_id)
    return Response(status_code=204)
