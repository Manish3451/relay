"""Tools that steer the call: hand over to a person, book a callback, answer from the knowledge base, hang up."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.calendar.availability import fits_hours
from app.calendar.hours import holiday_dates, spoken_label
from app.core.errors import AppError
from app.db.models import Call, ScheduledCall
from app.scheduler.compliance import check_outbound, contact_zone
from app.schemas.agent_spec import Outcome
from app.tools.common import emit
from app.tools.env import ToolEnv
from app.tools.registry import tool


class TransferArgs(BaseModel):
    reason: str = Field(min_length=1, max_length=300)


class CallbackArgs(BaseModel):
    when: datetime = Field(description="ISO 8601 date-time; without an offset it is read in the caller's time zone")
    purpose: str = Field(default="Callback the caller asked for", max_length=300)


class SearchArgs(BaseModel):
    query: str = Field(min_length=1, max_length=300)
    k: int = Field(default=3, ge=1, le=8)


class EndCallArgs(BaseModel):
    outcome: Outcome


@tool("transfer_to_human", TransferArgs, "Hand the call to a person at the business.",
      checked_by="only inside business hours and with a transfer number; otherwise take a message")
async def transfer_to_human(env: ToolEnv, args: TransferArgs) -> dict[str, Any]:
    number = env.ctx.spec.transfer_number
    if not number:
        raise AppError("no_transfer_number", "Nobody can take calls right now: take a message instead.",
                       status=409, fields={"take_message": True})
    cal = await env.calendar.settings()
    tz = await env.tz()
    if not fits_hours(cal.business_hours, tz, env.now, env.now + timedelta(minutes=1), holiday_dates(cal.holidays)):
        raise AppError("outside_hours", "The team is not in right now: take a message instead.", status=409,
                       fields={"take_message": True})
    env.remember("transferred", True)
    await emit(env, "transfer.requested", {"reason": args.reason, "to": number,
                                             "call_id": str(env.ctx.call_id) if env.ctx.call_id else None})
    return {"transferred": True, "to": number, "reason": args.reason}


async def _agent_id(env: ToolEnv):
    if env.ctx.agent_id:
        return env.ctx.agent_id
    if env.ctx.call_id:
        call = await env.session.get(Call, env.ctx.call_id)
        if call and call.agent_id:
            return call.agent_id
    raise AppError("no_agent", "This call has no agent to call back with.", status=409)


@tool("schedule_callback", CallbackArgs, "Book a call back to the caller at the time they asked for.",
      checked_by="in the caller's time zone; moved into calling hours; never to a do-not-call number")
async def schedule_callback(env: ToolEnv, args: CallbackArgs) -> dict[str, Any]:
    contact = await env.contact()
    tz = await contact_zone(env.session, env.ctx.org_id, contact)
    when = args.when if args.when.tzinfo else args.when.replace(tzinfo=tz)
    if when < env.now - timedelta(minutes=1):
        raise AppError("invalid_time", "That time has already passed.", status=422)
    when = max(when, env.now)
    verdict = await check_outbound(env.session, env.ctx.org_id, contact, when, caller_requested=True)
    moved = False
    if not verdict.allowed:
        if verdict.next_allowed_at is None:
            raise AppError("blocked", f"We cannot call this number back ({verdict.blocked_text()}).", status=409,
                           fields={"reasons": verdict.reasons})
        when, moved = verdict.next_allowed_at, True
    agent_id = await _agent_id(env)
    env.key("schedule_callback", contact.id)
    row = None
    if env.ctx.call_id:  # one callback per call: a change of mind moves it instead of adding a second
        row = await env.session.scalar(select(ScheduledCall).where(
            ScheduledCall.source == "callback", ScheduledCall.source_id == env.ctx.call_id,
            ScheduledCall.status == "scheduled"))
    if row is None:
        row = ScheduledCall(org_id=env.ctx.org_id, agent_id=agent_id, contact_id=contact.id, due_at=when,
                            source="callback", source_id=env.ctx.call_id, purpose=args.purpose, max_attempts=2,
                            backoff_minutes=[30], dedupe_key=f"callback:{env.ctx.call_id}" if env.ctx.call_id else None)
        env.session.add(row)
    else:
        row.due_at, row.purpose = when, args.purpose
    await env.session.flush()
    label = spoken_label(when, tz)
    env.remember("callback_scheduled", str(row.id))
    await emit(env, "callback.scheduled", {"scheduled_call_id": str(row.id), "due_at": when.isoformat(),
                                             "contact_id": str(contact.id)})
    return {"scheduled": True, "scheduled_call_id": str(row.id), "due_at": when.isoformat(), "label": label,
            "time_zone": tz.key, "moved": moved, "reasons": verdict.reasons if moved else []}


@tool("search_knowledge", SearchArgs, "Look up the business's own documents to answer a question.",
      checked_by="answers must quote a returned passage; nothing found = say you do not know")
async def search_knowledge(env: ToolEnv, args: SearchArgs) -> dict[str, Any]:
    from app.kb.search import search  # the knowledge base module (core)

    hits = await search(env.session, env.ctx.org_id, args.query, env.ctx.agent_id, args.k)
    return {"query": args.query, "hits": [_hit(h) for h in hits]}


def _hit(h: Any) -> dict[str, Any]:
    get = h.get if isinstance(h, dict) else lambda k, d=None: getattr(h, k, d)
    return {"chunk_id": str(get("chunk_id")), "title": get("title", ""), "text": get("text", ""),
            "score": round(float(get("score", 0.0)), 4)}


@tool("end_call", EndCallArgs, "Hang up, with the call's outcome.",
      checked_by="the outcome must be one of the agent's allowed outcomes")
async def end_call(env: ToolEnv, args: EndCallArgs) -> dict[str, Any]:
    if args.outcome not in env.ctx.spec.outcomes:
        raise AppError("invalid_outcome", f"{args.outcome} is not an outcome of this agent.", status=422,
                       fields={"allowed": list(env.ctx.spec.outcomes)})
    env.remember("ended", args.outcome)
    return {"ended": True, "outcome": args.outcome}
