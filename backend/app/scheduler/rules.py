"""Recurring rules → scheduled calls. "Every Monday at 9, remind tomorrow's bookings" is one call_rules row;
each tick turns the occurrences that came due into scheduled_calls rows.

    rrule "FREQ=WEEKLY;BYDAY=MO;BYHOUR=9;BYMINUTE=0" read as LOCAL wall-clock time in the rule's time zone
       (9 am stays 9 am across daylight saving)
    occurrences in (last run, now] ─► audience ─► one scheduled call per contact
       dedupe_key "rule:<rule>:<when>:<contact or booking>" + UNIQUE (org_id, dedupe_key): a tick that runs twice,
       or two workers at once, can never create the same call twice (INSERT ... ON CONFLICT DO NOTHING)

A worker that was down for a week does not dial a week of old reminders: only the last CATCH_UP is replayed.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from dateutil.rrule import rrulestr
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.calendar.hours import spoken_label
from app.core.errors import AppError
from app.db.models import Booking, CallRule, Contact, ScheduledCall, Service

CATCH_UP = timedelta(days=1)


def _rule(text: str, tz: ZoneInfo, anchor: datetime):
    """Parse RRULE text; dtstart = anchor's local wall-clock time (gives BYHOUR/BYMINUTE defaults)."""
    try:
        start = anchor.astimezone(tz).replace(tzinfo=None, second=0, microsecond=0)
        return rrulestr(text.removeprefix("RRULE:"), dtstart=start)
    except (ValueError, TypeError) as exc:
        raise AppError("invalid", f"Not a valid recurrence rule: {exc}", status=422,
                       fields={"rrule": str(exc)}) from exc


def _aware(naive: datetime, tz: ZoneInfo) -> datetime:
    return naive.replace(tzinfo=tz).astimezone(UTC)


def occurrences(text: str, tz_name: str, anchor: datetime, after: datetime, until: datetime) -> list[datetime]:
    tz = ZoneInfo(tz_name)
    rule = _rule(text, tz, anchor)
    lo = after.astimezone(tz).replace(tzinfo=None)
    hi = until.astimezone(tz).replace(tzinfo=None)
    return [_aware(o, tz) for o in rule.between(lo, hi, inc=True) if _aware(o, tz) > after]


def preview(text: str, tz_name: str, count: int, now: datetime, anchor: datetime | None = None) -> list[datetime]:
    """The next `count` times a rule would fire (for the rule editor)."""
    tz = ZoneInfo(tz_name)
    rule = _rule(text, tz, anchor or now)
    out: list[datetime] = []
    cursor = now.astimezone(tz).replace(tzinfo=None)
    while len(out) < count:
        nxt = rule.after(cursor)
        if nxt is None:
            break
        out.append(_aware(nxt, tz))
        cursor = nxt
    return out


async def _targets(session: AsyncSession, rule: CallRule, at: datetime) -> list[tuple[str, object, str]]:
    """(dedupe suffix, contact id, purpose) for one occurrence of a rule."""
    audience = rule.audience or {}
    if audience.get("kind") == "tomorrow_bookings":
        tz = ZoneInfo(rule.time_zone)
        day = at.astimezone(tz).date() + timedelta(days=1)
        start = datetime.combine(day, datetime.min.time(), tz)
        rows = await session.execute(
            select(Booking.id, Booking.contact_id, Booking.starts_at, Service.name)
            .join(Service, Service.id == Booking.service_id)
            .where(Booking.org_id == rule.org_id, Booking.status == "confirmed",
                   Booking.starts_at >= start, Booking.starts_at < start + timedelta(days=1)))
        return [(f"booking:{bid}", cid, f"{rule.purpose or 'Reminder'}: {svc} at {spoken_label(st, tz)}".strip())
                for bid, cid, st, svc in rows]
    ids = audience.get("contact_ids") or []
    if not ids:
        return []
    found = await session.scalars(select(Contact.id).where(Contact.org_id == rule.org_id, Contact.id.in_(ids)))
    return [(f"contact:{cid}", cid, rule.purpose) for cid in found]


async def expand_rules(session: AsyncSession, now: datetime | None = None, org_id: uuid.UUID | None = None) -> int:
    """Create the scheduled calls of every rule occurrence that is due (only org_id's rules if given).
    Returns how many rows were created."""
    now = now or datetime.now(UTC)
    query = select(CallRule).where(
        CallRule.active.is_(True), or_(CallRule.next_run_at.is_(None), CallRule.next_run_at <= now))
    if org_id is not None:
        query = query.where(CallRule.org_id == org_id)
    rules = await session.scalars(query.with_for_update(skip_locked=True))
    created = 0
    for rule in rules:
        after = max(rule.last_run_at or rule.created_at, now - CATCH_UP)
        for at in occurrences(rule.rrule, rule.time_zone, rule.created_at, after, now):
            for suffix, contact_id, purpose in await _targets(session, rule, at):
                result = await session.execute(insert(ScheduledCall).values(
                    org_id=rule.org_id, agent_id=rule.agent_id, contact_id=contact_id, due_at=at, source="rule",
                    source_id=rule.id, purpose=purpose, status="scheduled", attempts=0, max_attempts=3,
                    backoff_minutes=[15, 60, 1440], dedupe_key=f"rule:{rule.id}:{at:%Y%m%dT%H%M}:{suffix}"[:128],
                ).on_conflict_do_nothing(constraint="scheduled_once").returning(ScheduledCall.id))
                created += result.scalar_one_or_none() is not None
        rule.last_run_at = now
        upcoming = preview(rule.rrule, rule.time_zone, 1, now, rule.created_at)
        rule.next_run_at = upcoming[0] if upcoming else None
        if not upcoming:
            rule.active = False  # COUNT= / UNTIL= rules end
    return created
