"""How an outbound try ends, reported by whoever saw it end. All paths use policy.after_failed_try.

    browser pretend phone   answer_attempt()  → the voice side starts a call session
                            decline_attempt() → busy, retry later
    Twilio status callback  record_dial_result(attempt, "no_answer" | "busy" | "failed" | "answered")
    the call itself ends    record_outbound_result(attempt, call, outcome)
                              voicemail → counts as no answer (retry); anything else → done
                              (a missed goal also gets a follow-up call, created by postcall/service.py)

Every function locks the attempt row, so a late Twilio callback and the ring timeout cannot both apply.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, not_found
from app.db.models import Agent, CallAttempt, Contact, ScheduledCall
from app.db.session import system_session
from app.scheduler.policy import after_failed_try, sync_campaign_contact


@dataclass(frozen=True)
class RingingCall:
    """An outbound call waiting to be answered (Live calls page), or just answered (to start the session)."""

    attempt_id: uuid.UUID
    scheduled_call_id: uuid.UUID
    org_id: uuid.UUID
    agent_id: uuid.UUID
    agent_name: str
    contact_id: uuid.UUID
    contact_name: str
    to_number: str
    purpose: str
    ring_expires_at: datetime | None


async def _load(session: AsyncSession, attempt_id: uuid.UUID) -> tuple[CallAttempt, ScheduledCall]:
    attempt = await session.get(CallAttempt, attempt_id, with_for_update=True)
    if attempt is None:
        raise not_found("call attempt")
    sc = await session.get(ScheduledCall, attempt.scheduled_call_id, with_for_update=True)
    assert sc is not None  # FK
    return attempt, sc


async def ringing_calls(session: AsyncSession, now: datetime | None = None) -> list[RingingCall]:
    """Attempts ringing right now in the session's org (RLS scopes it)."""
    now = now or datetime.now(UTC)
    rows = await session.execute(
        select(CallAttempt, ScheduledCall, Contact, Agent)
        .join(ScheduledCall, ScheduledCall.id == CallAttempt.scheduled_call_id)
        .join(Contact, Contact.id == ScheduledCall.contact_id)
        .join(Agent, Agent.id == ScheduledCall.agent_id)
        .where(CallAttempt.result == "ringing", CallAttempt.ring_expires_at > now)
        .order_by(CallAttempt.started_at))
    return [_ringing(a, sc, c, ag) for a, sc, c, ag in rows]


def _ringing(a: CallAttempt, sc: ScheduledCall, c: Contact, ag: Agent) -> RingingCall:
    return RingingCall(a.id, sc.id, sc.org_id, ag.id, ag.name, c.id, c.name, c.phone_e164, sc.purpose,
                       a.ring_expires_at)


async def answer_attempt(attempt_id: uuid.UUID, now: datetime | None = None) -> RingingCall:
    """The pretend phone (or Twilio) picked up. Raises conflict if it stopped ringing meanwhile."""
    now = now or datetime.now(UTC)
    async with system_session() as s:
        attempt, sc = await _load(s, attempt_id)
        if attempt.result != "ringing" or (attempt.ring_expires_at and attempt.ring_expires_at <= now):
            raise AppError("conflict", "This call is no longer ringing.", status=409)
        attempt.result = "answered"
        contact = await s.get(Contact, sc.contact_id)
        agent = await s.get(Agent, sc.agent_id)
        assert contact is not None and agent is not None
        return _ringing(attempt, sc, contact, agent)


async def _fail(attempt_id: uuid.UUID, result: str, reason: str | None, now: datetime) -> None:
    async with system_session() as s:
        attempt, sc = await _load(s, attempt_id)
        if attempt.result not in ("ringing", "answered"):
            return  # already settled (timeout or an earlier callback): nothing to change
        attempt.result, attempt.reason, attempt.ended_at = result, reason, now
        after_failed_try(sc, result, now)
        await sync_campaign_contact(s, sc)


async def decline_attempt(attempt_id: uuid.UUID, now: datetime | None = None) -> None:
    await _fail(attempt_id, "busy", "declined", now or datetime.now(UTC))


async def record_dial_result(attempt_id: uuid.UUID, result: str, reason: str | None = None,
                             now: datetime | None = None) -> None:
    """For a telephony status callback: "answered" (just marks it), or "no_answer" / "busy" / "failed"."""
    now = now or datetime.now(UTC)
    if result == "answered":
        async with system_session() as s:
            attempt, _ = await _load(s, attempt_id)
            if attempt.result == "ringing":
                attempt.result = "answered"
        return
    if result not in ("no_answer", "busy", "failed"):
        raise ValueError(f"unknown dial result {result!r}")
    await _fail(attempt_id, result, reason, now)


async def record_outbound_result(attempt_id: uuid.UUID, call_id: uuid.UUID | None, outcome: str | None,
                                 now: datetime | None = None) -> str:
    """The answered call ended with `outcome`. Returns the scheduled call's new status."""
    now = now or datetime.now(UTC)
    async with system_session() as s:
        attempt, sc = await _load(s, attempt_id)
        attempt.call_id = call_id or attempt.call_id
        attempt.ended_at = now
        if outcome == "voicemail":
            attempt.result, attempt.reason = "no_answer", "voicemail"
            after_failed_try(sc, "no_answer", now)
        else:
            attempt.result = "answered"
            sc.status, sc.last_reason = "done", outcome
        contact = await s.get(Contact, sc.contact_id)
        if contact is not None:
            contact.last_called_at = now
        await sync_campaign_contact(s, sc)
        return sc.status
