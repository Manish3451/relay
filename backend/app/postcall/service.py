"""After every call, in order, each step logged as a tool_runs row (tool "postcall.<step>"):

    call ends ─► 1 summary + outcome   from the tool log, not from what anyone said: a call only counts as
                                       "booked" if book_slot really succeeded (a claimed outcome is corrected)
              ─► 2 confirmation        booked, agent wants one, none sent on the call yet → SMS / email
              ─► 3 CRM update          contact.last_called_at + one dated note line
              ─► 4 webhook call.ended  signed, retried by the scheduler tick
              ─► 5 follow-up call      goal missed (no_action / failed) → a scheduled call after N hours
                                       (dedupe_key "followup:<call>": never twice)

Runs once per call: a second run finds postcall.summary in the log and returns at once. Deterministic and free:
no language model is used here.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.calendar.hours import spoken_label
from app.calendar.service import CalendarService
from app.core.errors import AppError
from app.db.models import Agent, AgentVersion, Booking, Call, Contact, Message, ScheduledCall, Service, ToolRun, Turn
from app.db.session import org_session
from app.messaging.port import MessagingPort
from app.messaging.service import get_messenger, send_message
from app.schemas.agent_spec import AgentSpec
from app.tools.comms import confirmation_text
from app.webhooks.sender import kick, send_event

MISSED = ("no_action", "failed")
# Successful tool → the outcome it proves, strongest first.
PROOF = (("book_slot", "booked"), ("reschedule_booking", "rescheduled"), ("cancel_booking", "cancelled"),
         ("transfer_to_human", "transferred"), ("schedule_callback", "callback_scheduled"),
         ("take_message", "message_taken"), ("search_knowledge", "info_given"))
NEEDS_PROOF = {outcome for _, outcome in PROOF} - {"info_given"}


@dataclass
class PostCallReport:
    outcome: str | None
    summary: str
    steps: list[str] = field(default_factory=list)  # what ran, e.g. ["summary", "confirmation", "crm", ...]
    skipped: bool = False  # True when post-call had already run for this call


async def _spec(s: AsyncSession, call: Call) -> AgentSpec | None:
    if call.agent_id is None:
        return None
    if call.agent_version is not None:
        version = await s.scalar(select(AgentVersion).where(
            AgentVersion.agent_id == call.agent_id, AgentVersion.version == call.agent_version))
        if version is not None:
            return AgentSpec.model_validate(version.spec)
    agent = await s.get(Agent, call.agent_id)
    return AgentSpec.model_validate(agent.draft) if agent else None


def derive_outcome(claimed: str | None, ok_tools: list[str]) -> tuple[str, bool]:
    """(outcome, corrected). A claimed outcome that needs a tool which never succeeded is replaced."""
    proven = [o for t, o in PROOF if t in ok_tools]
    if claimed is None:
        return (proven[0] if proven else "no_action"), False
    if claimed in NEEDS_PROOF and claimed not in proven:
        return (proven[0] if proven else "no_action"), True
    return claimed, False


def _summary(call: Call, turns: list[Turn], runs: list[ToolRun], outcome: str, corrected: bool,
             booking_text: str | None) -> str:
    caller_turns = sum(1 for t in turns if t.speaker == "caller")
    seconds = round((call.duration_ms or 0) / 1000)
    parts = [f"{call.direction.capitalize()} call, {caller_turns} caller turns, {seconds} s.",
             f"Outcome: {outcome.replace('_', ' ')}."]
    if booking_text:
        parts.append(booking_text)
    failed = sorted({r.tool for r in runs if not r.ok})
    if failed:
        parts.append("Failed actions: " + ", ".join(failed) + ".")
    if corrected and call.outcome:
        parts.append(f"(The agent reported '{call.outcome}', which the tool log does not support.)")
    return " ".join(parts)


def _log(org_id: uuid.UUID, call_id: uuid.UUID, step: str, ok: bool, output: dict[str, Any],
         error: str | None = None) -> ToolRun:
    return ToolRun(org_id=org_id, call_id=call_id, tool=f"postcall.{step}", state="close", input={},
                   output=output, ok=ok, error=error, ms=0)


async def run_post_call(org_id: uuid.UUID, call_id: uuid.UUID, *, messenger: MessagingPort | None = None,
                        now: datetime | None = None) -> PostCallReport:
    now = now or datetime.now(UTC)
    messenger = messenger or get_messenger()
    async with org_session(org_id) as s:
        call = await s.get(Call, call_id, with_for_update=True)
        if call is None:
            raise AppError("not_found", "call not found", status=404)
        done = await s.scalar(select(ToolRun.id).where(ToolRun.call_id == call_id,
                                                       ToolRun.tool == "postcall.summary").limit(1))
        if done:
            return PostCallReport(call.outcome, call.summary, skipped=True)
        turns = list(await s.scalars(select(Turn).where(Turn.call_id == call_id).order_by(Turn.idx)))
        runs = list(await s.scalars(select(ToolRun).where(ToolRun.call_id == call_id).order_by(ToolRun.created_at)))
        spec = await _spec(s, call)
        ok_tools = [r.tool for r in runs if r.ok]
        outcome, corrected = derive_outcome(call.outcome, ok_tools)
        report = PostCallReport(outcome, "")

        booking = None
        booking_ids = [r.output.get("booking_id") for r in runs if r.ok and r.tool in ("book_slot",
                                                                                      "reschedule_booking")]
        if booking_ids and booking_ids[-1]:
            booking = await s.get(Booking, uuid.UUID(booking_ids[-1]))
        cal = CalendarService(s, org_id)
        tz = await cal.tz()
        service = await s.get(Service, booking.service_id) if booking else None
        booking_text = (f"Booked {service.name if service else 'a slot'} for {spoken_label(booking.starts_at, tz)}."
                        if booking and booking.status == "confirmed" else None)

        call.outcome = outcome
        call.summary = _summary(call, turns, runs, outcome, corrected, booking_text)
        call.ended_at = call.ended_at or now
        if call.status in ("live", "ringing"):
            call.status = "ended"
        report.summary = call.summary
        s.add(_log(org_id, call_id, "summary", True, {"outcome": outcome, "corrected": corrected,
                                                      "summary": call.summary}))
        report.steps.append("summary")

        contact = await s.get(Contact, call.contact_id) if call.contact_id else None
        after = spec.after_call if spec else None

        if (booking is not None and booking.status == "confirmed" and contact is not None and after
                and after.send_confirmation and not call.is_test):
            channel = after.confirmation_channel
            to = contact.phone_e164 if channel == "sms" else contact.email
            sent = await s.scalar(select(Message.id).where(Message.booking_id == booking.id,
                                                           Message.channel == channel, Message.status != "failed"))
            if to and not sent and booking_text:
                msg = await send_message(s, org_id, messenger, channel, to,
                                         confirmation_text(spec.business_name, service.name if service else "",
                                                           spoken_label(booking.starts_at, tz)),
                                         subject="Your booking is confirmed", call_id=call_id,
                                         booking_id=booking.id, contact_id=contact.id)
                s.add(_log(org_id, call_id, "confirmation", msg.status != "failed",
                           {"channel": channel, "status": msg.status}, msg.error))
                report.steps.append("confirmation")

        if contact is not None and (after is None or after.update_crm):
            contact.last_called_at = call.ended_at
            stamp = call.ended_at.astimezone(tz).strftime("%Y-%m-%d")
            contact.notes = (contact.notes + "\n" if contact.notes else "") + f"{stamp} call #{call.number}: " \
                f"{outcome.replace('_', ' ')}"
            s.add(_log(org_id, call_id, "crm", True, {"contact_id": str(contact.id)}))
            report.steps.append("crm")

        if after is None or after.webhook:
            queued = await send_event(s, org_id, "call.ended", {
                "call_id": str(call_id), "number": call.number, "direction": call.direction, "outcome": outcome,
                "summary": call.summary, "contact_id": str(contact.id) if contact else None,
                "booking_id": str(booking.id) if booking else None}, now)
            s.add(_log(org_id, call_id, "webhook", True, {"event": "call.ended", "queued": queued}))
            report.steps.append("webhook")

        if (outcome in MISSED and contact is not None and after and after.follow_up_if_missed
                and call.agent_id and not call.is_test):
            due = (call.ended_at or now) + timedelta(hours=after.follow_up_delay_hours)
            result = await s.execute(insert(ScheduledCall).values(
                org_id=org_id, agent_id=call.agent_id, contact_id=contact.id, due_at=due, source="follow_up",
                source_id=call_id, purpose=f"Follow up on call #{call.number}", status="scheduled", attempts=0,
                max_attempts=2, backoff_minutes=[60, 1440], dedupe_key=f"followup:{call_id}",
            ).on_conflict_do_nothing(constraint="scheduled_once").returning(ScheduledCall.id))
            s.add(_log(org_id, call_id, "follow_up", True, {"due_at": due.isoformat(),
                                                            "created": result.scalar_one_or_none() is not None}))
            report.steps.append("follow_up")
    kick()
    return report
