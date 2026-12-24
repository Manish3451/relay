"""The compliance guard: checked in code before ANY outbound call is dialled. A "no" is final for that attempt.

    contact on the org's do-not-call list?            → "dnc"                    (never dialled, not even later)
    contact has not agreed to outbound calls?         → "no_consent"             (a callback the caller asked for
                                                                                   counts as agreement for that call)
    the contact's local time outside calling hours?   → "outside_calling_hours"  ┐ soft: next_allowed_at says
    the contact's local date a holiday?               → "holiday"                ┘ when it would be allowed

Times are judged in the CONTACT's time zone (else the business's): 9 am in New York is not 9 am in London.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.calendar.defaults import CALLING_HOURS
from app.calendar.hours import DAY_KEYS, holiday_dates, local_instant, parse_hhmm
from app.db.models import CalendarSettings, Contact, DncNumber, Org

HARD = ("dnc", "no_consent")
REASON_TEXT = {"dnc": "DNC", "no_consent": "no consent", "outside_calling_hours": "outside calling hours",
               "holiday": "holiday"}
SEARCH_DAYS = 14


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    reasons: list[str] = field(default_factory=list)
    next_allowed_at: datetime | None = None

    def blocked_text(self) -> str:
        """'blocked: DNC' / 'blocked: no consent, outside calling hours': what the UI shows on the attempt."""
        return "blocked: " + ", ".join(REASON_TEXT.get(r, r) for r in self.reasons)


def time_reasons(at: datetime, tz: ZoneInfo, calling_hours: dict[str, Any], holidays: set[date]) -> list[str]:
    local = at.astimezone(tz)
    reasons = []
    if local.date() in holidays:
        reasons.append("holiday")
    start, end = parse_hhmm(calling_hours["start"]), parse_hhmm(calling_hours["end"])
    if DAY_KEYS[local.weekday()] not in calling_hours.get("days", DAY_KEYS) or not start <= local.time() < end:
        reasons.append("outside_calling_hours")
    return reasons


def next_allowed(at: datetime, tz: ZoneInfo, calling_hours: dict[str, Any], holidays: set[date]) -> datetime | None:
    """The first moment at or after `at` inside calling hours on a non-holiday, within SEARCH_DAYS."""
    start, end = parse_hhmm(calling_hours["start"]), parse_hhmm(calling_hours["end"])
    first = at.astimezone(tz).date()
    for offset in range(SEARCH_DAYS + 1):
        day = first + timedelta(days=offset)
        if day in holidays or DAY_KEYS[day.weekday()] not in calling_hours.get("days", DAY_KEYS):
            continue
        opens, closes = local_instant(day, start, tz), local_instant(day, end, tz)
        if opens is None or closes is None:
            continue
        candidate = max(at, opens)
        if candidate < closes:
            return candidate
    return None


async def contact_zone(session: AsyncSession, org_id: uuid.UUID, contact: Contact) -> ZoneInfo:
    if contact.time_zone:
        return ZoneInfo(contact.time_zone)
    cal = await session.get(CalendarSettings, org_id)
    if cal is not None:
        return ZoneInfo(cal.time_zone)
    org = await session.get(Org, org_id)
    return ZoneInfo(org.time_zone if org else "UTC")


async def check_outbound(session: AsyncSession, org_id: uuid.UUID, contact: Contact, at: datetime | None = None,
                         *, caller_requested: bool = False) -> Verdict:
    """May we dial `contact` at `at`? caller_requested=True for a callback the person asked for on a call."""
    at = at or datetime.now(UTC)
    reasons: list[str] = []
    on_dnc = await session.scalar(select(DncNumber.id).where(
        DncNumber.org_id == org_id, DncNumber.phone_e164 == contact.phone_e164).limit(1))
    if on_dnc:
        reasons.append("dnc")
    if not contact.consent_outbound and not caller_requested:
        reasons.append("no_consent")
    cal = await session.get(CalendarSettings, org_id)
    hours = cal.calling_hours if cal else CALLING_HOURS
    holidays = holiday_dates(cal.holidays if cal else [])
    tz = await contact_zone(session, org_id, contact)
    reasons += time_reasons(at, tz, hours, holidays)
    if not reasons:
        return Verdict(True)
    soonest = None if any(r in HARD for r in reasons) else next_allowed(at, tz, hours, holidays)
    return Verdict(False, reasons, soonest)
