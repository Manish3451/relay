"""Opening hours as plain data, and the clock arithmetic around them (time zones, DST, parts of the day).

    business_hours = {"mon": [["09:00", "12:00"], ["13:00", "17:00"]], ..., "sun": []}   (local wall-clock times)

Wall-clock times are turned into real instants only at the last moment, with the zone's rules for THAT date,
so "09:00" stays 09:00 local on both sides of a daylight-saving change (it is 14:00 UTC in winter in New York,
13:00 UTC in summer).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

DAY_KEYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")  # index = date.weekday()
PartOfDay = Literal["morning", "afternoon", "evening"]


def parse_hhmm(value: str) -> time:
    hours, minutes = value.split(":")
    return time(int(hours), int(minutes))


def windows_for(hours: dict[str, Any], day: date) -> list[tuple[time, time]]:
    """The open windows on one local date, e.g. [(09:00, 12:00), (13:00, 17:00)]; [] when closed."""
    out = []
    for start, end in hours.get(DAY_KEYS[day.weekday()], []) or []:
        s, e = parse_hhmm(start), parse_hhmm(end)
        if e > s:
            out.append((s, e))
    return out


def local_instant(day: date, at: time, tz: ZoneInfo) -> datetime | None:
    """date + wall-clock time in tz → an aware UTC datetime. None if that wall-clock time does not exist
    (the skipped hour when clocks spring forward)."""
    naive = datetime.combine(day, at)
    aware = naive.replace(tzinfo=tz)
    back = aware.astimezone(UTC).astimezone(tz).replace(tzinfo=None)
    if back != naive:
        return None
    return aware.astimezone(UTC)


def part_of_day(local: datetime) -> PartOfDay:
    if local.hour < 12:
        return "morning"
    if local.hour < 17:
        return "afternoon"
    return "evening"


def holiday_dates(holidays: list[Any]) -> set[date]:
    return {date.fromisoformat(str(h)) for h in holidays or []}


def spoken_label(at: datetime, tz: ZoneInfo) -> str:
    """'Thu 24 Dec, 4:30 PM' in the business's zone: what the agent reads out and the UI shows."""
    local = at.astimezone(tz)
    clock = local.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")
    return f"{local.strftime('%a %d %b')}, {clock}"


def daterange(first: date, days: int) -> list[date]:
    return [first + timedelta(days=i) for i in range(max(days, 1))]
