"""Campaign windows and retry timing: pure clock arithmetic, no database.

    window = {"days": ["tue", "wed", "thu"], "start": "10:00", "end": "17:00"}   (the contact's local time)

    next_window_open(at)      the first moment >= at inside the window (None if the campaign has ended)
    spread(first, i, pace)    contact number i of a list starts i*pace after `first`, rolling over to the next
                              window when today's is full: 240 contacts never ring at the same minute
    backoff_delay(n, steps)   the wait after the n-th failed try: [15, 60, 1440] min → 15 min, 1 h, then a day
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.calendar.hours import DAY_KEYS, local_instant, parse_hhmm

SEARCH_DAYS = 60


def _bounds(day: date, window: dict[str, Any], tz: ZoneInfo) -> tuple[datetime, datetime] | None:
    if DAY_KEYS[day.weekday()] not in window.get("days", DAY_KEYS):
        return None
    opens = local_instant(day, parse_hhmm(window["start"]), tz)
    closes = local_instant(day, parse_hhmm(window["end"]), tz)
    if opens is None or closes is None or closes <= opens:
        return None
    return opens, closes


def next_window_open(at: datetime, window: dict[str, Any], tz: ZoneInfo, starts_on: date | None = None,
                     ends_on: date | None = None) -> datetime | None:
    first = at.astimezone(tz).date()
    if starts_on and starts_on > first:
        first = starts_on
    for offset in range(SEARCH_DAYS):
        day = first + timedelta(days=offset)
        if ends_on and day > ends_on:
            return None
        bounds = _bounds(day, window, tz)
        if bounds and max(at, bounds[0]) < bounds[1]:
            return max(at, bounds[0])
    return None


def in_window(at: datetime, window: dict[str, Any], tz: ZoneInfo) -> bool:
    bounds = _bounds(at.astimezone(tz).date(), window, tz)
    return bool(bounds and bounds[0] <= at < bounds[1])


def spread(first_open: datetime, index: int, pace: timedelta, window: dict[str, Any], tz: ZoneInfo,
           ends_on: date | None = None) -> datetime | None:
    """first_open + index*pace, counting only time inside the window."""
    at, remaining = first_open, pace * index
    while True:
        bounds = _bounds(at.astimezone(tz).date(), window, tz)
        if bounds and at + remaining < bounds[1]:
            return at + remaining
        if bounds:
            remaining -= bounds[1] - at
        nxt = next_window_open((bounds[1] if bounds else at) + timedelta(seconds=1), window, tz, None, ends_on)
        if nxt is None:
            return None
        at = nxt


def backoff_delay(failed_tries: int, steps: list[int]) -> timedelta:
    steps = steps or [15]
    return timedelta(minutes=steps[min(max(failed_tries, 1), len(steps)) - 1])
