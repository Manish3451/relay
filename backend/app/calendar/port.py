"""The calendar port: what Relay needs from an EXTERNAL calendar (Google, Cal.com), and nothing more.

    Relay's own tables are always the referee:  bookings + the no_overlap constraint decide who gets a slot.
    An external calendar only (1) adds busy times we must not offer, and (2) receives a copy of each booking.

    adapter      busy()                      push(booking)                remove(ref)
    builtin      []                          nothing to do (None)         nothing to do
    google       freeBusy query              events.insert → event id     events.delete
    calcom       bookings in the range       POST /v2/bookings → uid      cancel
    unavailable  raises CalendarUnavailable  raises                       raises   (drills and evals: "calendar down")

A failing busy() raises CalendarUnavailable: the tool reports error "unavailable" and the agent hands over,
instead of offering times that might be taken.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

Interval = tuple[datetime, datetime]


class CalendarUnavailable(RuntimeError):
    """The external calendar did not answer (or answered with an error)."""


@dataclass(frozen=True)
class BookingCopy:
    """What an external calendar is told about a booking (no ids it could misuse)."""

    title: str
    starts_at: datetime
    ends_at: datetime
    description: str


class CalendarPort(Protocol):
    name: str

    async def busy(self, start: datetime, end: datetime) -> list[Interval]: ...

    async def push(self, booking: BookingCopy) -> str | None:
        """Copy the booking out; returns the external id (None when there is nothing external)."""
        ...

    async def remove(self, external_ref: str) -> None: ...


class BuiltinCalendar:
    """The default: Relay's own calendar only. Nothing external to ask or tell."""

    name = "builtin"

    async def busy(self, start: datetime, end: datetime) -> list[Interval]:
        return []

    async def push(self, booking: BookingCopy) -> str | None:
        return None

    async def remove(self, external_ref: str) -> None:
        return None


class UnavailableCalendar:
    """A calendar that is down. Used by the eval scenarios "calendar API down" and by tests."""

    name = "unavailable"

    async def busy(self, start: datetime, end: datetime) -> list[Interval]:
        raise CalendarUnavailable("calendar is not answering")

    async def push(self, booking: BookingCopy) -> str | None:
        raise CalendarUnavailable("calendar is not answering")

    async def remove(self, external_ref: str) -> None:
        raise CalendarUnavailable("calendar is not answering")
