"""Calendar tools: what is free, book, move, cancel, list. The model passes slot ids it was shown; the calendar
service re-checks each one and Postgres refuses a double booking, so a confused model cannot book a taken time."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from app.calendar.port import CalendarPort
from app.calendar.service import Slot, push_booking
from app.db.models import Booking, Resource, Service
from app.tools.common import emit, target_booking
from app.tools.env import ToolEnv
from app.tools.registry import tool
from app.tools.views import booking_view

MAX_OFFERED = 6  # enough to choose from; the agent reads out two or three
LOOK_AHEAD_DAYS = 7  # when the asked day is full, the next free time within a week


class CheckAvailabilityArgs(BaseModel):
    service: str | None = Field(default=None, description="The service the caller wants; empty = the default")
    day: date | None = Field(default=None, description="YYYY-MM-DD; empty = today")
    part_of_day: Literal["morning", "afternoon", "evening"] | None = None
    days: int = Field(default=1, ge=1, le=7, description="How many days from `day` to search")
    time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$",
                             description="HH:MM the caller asked for; the nearest free times come first")


class BookSlotArgs(BaseModel):
    slot_id: str = Field(description="A slot_id returned by check_availability")


class RescheduleArgs(BaseModel):
    new_slot_id: str = Field(description="A slot_id returned by check_availability")
    booking_id: uuid.UUID | None = Field(default=None, description="Empty = the caller's next booking")


class CancelArgs(BaseModel):
    booking_id: uuid.UUID | None = Field(default=None, description="Empty = the caller's next booking")


class NoArgs(BaseModel):
    pass


def _slot_view(s: Slot) -> dict[str, Any]:
    return {"slot_id": s.slot_id, "label": s.label, "starts_at": s.starts_at.isoformat(),
            "with": s.resource_name}


def _distinct_times(slots: list[Slot]) -> list[Slot]:
    """One slot per start time (callers choose a time, not a technician)."""
    seen: set[object] = set()
    out = []
    for s in slots:
        if s.starts_at not in seen:
            seen.add(s.starts_at)
            out.append(s)
    return out


def _nearest_first(slots: list[Slot], wanted: str, tz: ZoneInfo) -> list[Slot]:
    """Order by day, then by distance from the asked wall-clock time ("3 pm" → 15:00, 14:30, 15:30, ...)."""
    hh, mm = (int(x) for x in wanted.split(":"))
    target = hh * 60 + mm

    def distance(s: Slot) -> tuple[object, int]:
        local = s.starts_at.astimezone(tz)
        return local.date(), abs(local.hour * 60 + local.minute - target)

    return sorted(slots, key=distance)


def _after_booking(env: ToolEnv, booking_id: uuid.UUID) -> None:
    port: CalendarPort = env.calendar.port
    org_id = env.ctx.org_id

    async def push() -> None:
        await push_booking(org_id, booking_id, port)

    if port.name != "builtin":
        env.later(push)


async def _booking_view(env: ToolEnv, b: Booking) -> dict[str, Any]:
    service = await env.session.get(Service, b.service_id)
    resource = await env.session.get(Resource, b.resource_id)
    return booking_view(b, await env.tz(), service.name if service else "", resource.name if resource else "")


@tool("check_availability", CheckAvailabilityArgs, "List free times for a service on a day.",
      checked_by="opening hours, holidays, notice and horizon, buffers, existing bookings, external calendar")
async def check_availability(env: ToolEnv, args: CheckAvailabilityArgs) -> dict[str, Any]:
    service = await env.calendar.find_service(args.service, env.ctx.spec.default_service)
    tz = await env.tz()
    day = args.day or env.now.astimezone(tz).date()
    slots = _distinct_times(await env.calendar.availability(service, day, args.days, args.part_of_day, env.now))
    if args.time:
        slots = _nearest_first(slots, args.time, tz)
    offered = [_slot_view(s) for s in slots[:MAX_OFFERED]]
    next_available = None
    if not offered:
        later = _distinct_times(await env.calendar.availability(
            service, day + timedelta(days=args.days), LOOK_AHEAD_DAYS, args.part_of_day, env.now))
        if not later and args.part_of_day:
            later = _distinct_times(await env.calendar.availability(
                service, day + timedelta(days=args.days), LOOK_AHEAD_DAYS, None, env.now))
        next_available = _slot_view(later[0]) if later else None
    env.remember("offered_slots", offered + ([next_available] if next_available else []))
    env.remember("service", service.name)
    exact = bool(args.time and slots and slots[0].starts_at.astimezone(tz).strftime("%H:%M") == args.time)
    return {"service": service.name, "duration_minutes": service.duration_minutes, "day": day.isoformat(),
            "part_of_day": args.part_of_day, "time": args.time, "exact_match": exact, "slots": offered,
            "next_available": next_available}


@tool("book_slot", BookSlotArgs, "Book one of the offered slots for the identified caller.",
      checked_by="slot re-checked; no_overlap exclusion constraint; idempotency key made by code")
async def book_slot(env: ToolEnv, args: BookSlotArgs) -> dict[str, Any]:
    contact = await env.contact()
    key = env.key("book_slot", args.slot_id, contact.id)
    result = await env.calendar.book(args.slot_id, contact.id, key, env.ctx.call_id, now=env.now)
    env.remember("booking_id", str(result.booking.id))
    view = await _booking_view(env, result.booking)
    if result.created:
        _after_booking(env, result.booking.id)
        await emit(env, "booking.created", {**view, "contact_id": str(contact.id), "phone": contact.phone_e164})
    return {"booked": True, "already_booked": not result.created, **view}


@tool("reschedule_booking", RescheduleArgs, "Move the caller's booking to a new offered slot.",
      checked_by="only the caller's own booking; one transaction (old cancelled, new booked) or nothing")
async def reschedule_booking(env: ToolEnv, args: RescheduleArgs) -> dict[str, Any]:
    old = await target_booking(env, args.booking_id)
    key = env.key("reschedule_booking", old.id, args.new_slot_id)
    result = await env.calendar.reschedule(old.id, args.new_slot_id, key, old.contact_id, env.ctx.call_id, env.now)
    env.remember("booking_id", str(result.booking.id))
    view = await _booking_view(env, result.booking)
    if result.created:
        _after_booking(env, result.booking.id)
        await emit(env, "booking.rescheduled", {**view, "previous_booking_id": str(old.id)})
    return {"rescheduled": True, "previous_booking_id": str(old.id), **view}


@tool("cancel_booking", CancelArgs, "Cancel the caller's booking.",
      checked_by="only the caller's own booking")
async def cancel_booking(env: ToolEnv, args: CancelArgs) -> dict[str, Any]:
    booking = await env.calendar.cancel((await target_booking(env, args.booking_id)).id,
                                        (await env.contact()).id, env.now)
    view = await _booking_view(env, booking)
    await emit(env, "booking.cancelled", view)
    return {"cancelled": True, **view}


@tool("find_bookings", NoArgs, "List the caller's upcoming bookings.", checked_by="only the caller's own bookings")
async def find_bookings(env: ToolEnv, args: NoArgs) -> dict[str, Any]:
    contact = await env.contact()
    return {"bookings": [await _booking_view(env, b) for b in await env.calendar.upcoming(contact.id, env.now)]}
