"""Free slots, computed (never stored): opening hours minus bookings minus anything the external calendar says.

    for each day ─► for each resource that offers the service ─► its open windows (own hours or business hours)
        └► candidate starts every `step` minutes from the window start, while start + duration fits the window
           └► dropped if: before now + notice, after the horizon, on a holiday, overlapping a booking
              (bookings include their buffer) or an external busy time, or outside the asked part of the day

Pure functions only: the database part is in service.py, so this is easy to test (DST, holidays, buffers).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.calendar.hours import PartOfDay, local_instant, part_of_day, windows_for

Interval = tuple[datetime, datetime]


@dataclass(frozen=True)
class ResourceHours:
    id: uuid.UUID
    name: str
    hours: dict[str, Any]


@dataclass(frozen=True)
class FreeSlot:
    resource_id: uuid.UUID
    resource_name: str
    starts_at: datetime
    ends_at: datetime  # start + duration (what the caller books; the buffer is added on the booking row)


@dataclass
class SlotQuery:
    tz: ZoneInfo
    days: list[date]
    resources: list[ResourceHours]
    duration: timedelta
    buffer: timedelta
    step: timedelta
    earliest: datetime  # now + minimum notice
    latest: datetime  # now + horizon
    holidays: set[date] = field(default_factory=set)
    busy: dict[uuid.UUID, list[Interval]] = field(default_factory=dict)  # per resource, from bookings
    external_busy: list[Interval] = field(default_factory=list)  # whole external calendar
    part: PartOfDay | None = None


def _overlaps(start: datetime, end: datetime, intervals: list[Interval]) -> bool:
    return any(start < b_end and b_start < end for b_start, b_end in intervals)


def free_slots(q: SlotQuery) -> list[FreeSlot]:
    out: list[FreeSlot] = []
    for day in q.days:
        if day in q.holidays:
            continue
        for res in q.resources:
            taken = q.busy.get(res.id, [])
            for w_start, w_end in windows_for(res.hours, day):
                window_end = local_instant(day, w_end, q.tz)
                start = local_instant(day, w_start, q.tz)
                if start is None or window_end is None:
                    continue
                while start + q.duration <= window_end:
                    end = start + q.duration
                    blocked = end + q.buffer  # the booking row would hold the buffer too
                    if (q.earliest <= start <= q.latest
                            and (q.part is None or part_of_day(start.astimezone(q.tz)) == q.part)
                            and not _overlaps(start, blocked, taken)
                            and not _overlaps(start, end, q.external_busy)):
                        out.append(FreeSlot(res.id, res.name, start, end))
                    start += q.step
    out.sort(key=lambda s: (s.starts_at, s.resource_name))
    return out


def fits_hours(hours: dict[str, Any], tz: ZoneInfo, start: datetime, end: datetime, holidays: set[date]) -> bool:
    """Is [start, end) entirely inside one open window on its local day? Used to re-check a slot id at booking."""
    local_day = start.astimezone(tz).date()
    if local_day in holidays:
        return False
    for w_start, w_end in windows_for(hours, local_day):
        open_at, close_at = local_instant(local_day, w_start, tz), local_instant(local_day, w_end, tz)
        if open_at and close_at and open_at <= start and end <= close_at:
            return True
    return False
