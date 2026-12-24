"""The calendar, as the rest of the app uses it: settings, availability, book, reschedule, cancel.

    tool / API ──► CalendarService(session, org_id, port)
                     availability()  hours + bookings (+ external busy)  → [Slot] with slot ids
                     book(slot_id)   re-checks the slot, then INSERT; Postgres is the referee:
                                       no_overlap  violated → AppError slot_taken (someone else got it)
                                       one_per_key violated → the booking made by the first try (safe retry)
                     reschedule()    one transaction: old row cancelled, new row in (or neither)
                     cancel()        only the contact's own booking, when a contact is given

The external calendar (port) is told afterwards: push_booking() runs after the commit, and a failed push leaves
the booking as sync_status=pending_push for the scheduler tick to retry. A booking is never lost to a flaky API.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.calendar.availability import FreeSlot, ResourceHours, SlotQuery, fits_hours, free_slots
from app.calendar.defaults import default_settings
from app.calendar.hours import PartOfDay, daterange, holiday_dates, spoken_label
from app.calendar.port import BookingCopy, BuiltinCalendar, CalendarPort
from app.calendar.slots import SlotRef
from app.core.errors import AppError, not_found
from app.db.models import Booking, CalendarSettings, Contact, Org, Resource, Service
from app.db.session import org_session

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Slot:
    slot_id: str
    resource_id: uuid.UUID
    resource_name: str
    service_id: uuid.UUID
    starts_at: datetime
    ends_at: datetime
    label: str  # "Thu 07 Jan, 4:30 PM" in the business's time zone


@dataclass(frozen=True)
class BookResult:
    booking: Booking
    created: bool  # False = this was a retry and the first booking came back


def _constraint(exc: IntegrityError) -> str:
    diag = getattr(exc.orig, "diag", None)
    return getattr(diag, "constraint_name", "") or ""


class CalendarService:
    def __init__(self, session: AsyncSession, org_id: uuid.UUID, port: CalendarPort | None = None):
        self.s = session
        self.org_id = org_id
        self.port = port or BuiltinCalendar()

    # ------------------------------------------------------------ settings and catalogue
    async def settings(self) -> CalendarSettings:
        """The org's calendar settings; created with the defaults the first time they are needed."""
        row = await self.s.get(CalendarSettings, self.org_id)
        if row is None:
            org = await self.s.get(Org, self.org_id)
            row = CalendarSettings(org_id=self.org_id, **default_settings(org.time_zone if org else "UTC"))
            self.s.add(row)
            await self.s.flush()
        return row

    async def tz(self) -> ZoneInfo:
        return ZoneInfo((await self.settings()).time_zone)

    async def find_service(self, name: str | None, default: str | None = None) -> Service:
        """A service by the name the caller used ("boiler" finds "Boiler repair"). With no name: the agent's
        default, or the only active service. Unknown → AppError unknown_service listing what exists."""
        services = list(await self.s.scalars(select(Service).where(Service.active.is_(True)).order_by(Service.name)))
        wanted = (name or default or "").strip().lower()
        if wanted:
            exact = [sv for sv in services if sv.name.lower() == wanted]
            partial = [sv for sv in services if wanted in sv.name.lower() or sv.name.lower() in wanted]
            if exact or len(partial) == 1:
                return (exact or partial)[0]
        elif len(services) == 1:
            return services[0]
        raise AppError("unknown_service", "Which service? We offer: " + ", ".join(sv.name for sv in services),
                       status=422, fields={"services": [sv.name for sv in services]})

    async def _resources_for(self, service: Service) -> list[Resource]:
        rows = await self.s.scalars(select(Resource).where(Resource.active.is_(True)).order_by(Resource.name))
        return [r for r in rows if not r.service_ids or service.id in r.service_ids]

    def _buffer(self, service: Service, cal: CalendarSettings) -> timedelta:
        minutes = service.buffer_minutes if service.buffer_minutes is not None else cal.buffer_minutes
        return timedelta(minutes=minutes)

    # ------------------------------------------------------------ availability
    async def availability(self, service: Service, first_day: date | None = None, days: int = 1,
                           part: PartOfDay | None = None, now: datetime | None = None) -> list[Slot]:
        now = now or datetime.now(UTC)
        cal = await self.settings()
        tz = ZoneInfo(cal.time_zone)
        first_day = first_day or now.astimezone(tz).date()
        resources = await self._resources_for(service)
        day_list = daterange(first_day, min(days, cal.horizon_days or 1))
        range_start = datetime.combine(day_list[0], datetime.min.time(), tz).astimezone(UTC)
        range_end = datetime.combine(day_list[-1] + timedelta(days=1), datetime.min.time(), tz).astimezone(UTC)

        busy: dict[uuid.UUID, list[tuple[datetime, datetime]]] = {}
        rows = await self.s.execute(select(Booking.resource_id, Booking.starts_at, Booking.ends_at).where(
            Booking.status != "cancelled", Booking.starts_at < range_end, Booking.ends_at > range_start))
        for resource_id, start, end in rows:
            busy.setdefault(resource_id, []).append((start, end))
        external = await self.port.busy(range_start, range_end)  # raises CalendarUnavailable when down

        found = free_slots(SlotQuery(
            tz=tz, days=day_list,
            resources=[ResourceHours(r.id, r.name, r.working_hours or cal.business_hours) for r in resources],
            duration=timedelta(minutes=service.duration_minutes), buffer=self._buffer(service, cal),
            step=timedelta(minutes=cal.slot_minutes),
            earliest=now + timedelta(minutes=cal.min_notice_minutes), latest=now + timedelta(days=cal.horizon_days),
            holidays=holiday_dates(cal.holidays), busy=busy, external_busy=external, part=part))
        return [self._slot(f, service, tz) for f in found]

    def _slot(self, f: FreeSlot, service: Service, tz: ZoneInfo) -> Slot:
        ref = SlotRef(f.resource_id, f.starts_at, service.id)
        return Slot(ref.encode(), f.resource_id, f.resource_name, service.id, f.starts_at, f.ends_at,
                    spoken_label(f.starts_at, tz))

    async def _check_slot(self, ref: SlotRef, now: datetime) -> tuple[Service, Resource, datetime, datetime]:
        """Everything a slot id claims, checked again against the database (ids are never trusted)."""
        cal = await self.settings()
        tz = ZoneInfo(cal.time_zone)
        service = await self.s.get(Service, ref.service_id)
        resource = await self.s.get(Resource, ref.resource_id)
        if service is None or resource is None or not service.active or not resource.active:
            raise AppError("invalid_slot", "That slot is no longer offered.", status=422)
        if resource.service_ids and service.id not in resource.service_ids:
            raise AppError("invalid_slot", "That person or room does not offer this service.", status=422)
        start = ref.starts_at
        end = start + timedelta(minutes=service.duration_minutes)
        if start < now + timedelta(minutes=cal.min_notice_minutes) or start > now + timedelta(days=cal.horizon_days):
            raise AppError("invalid_slot", "That time is too soon or too far ahead to book.", status=422)
        if not fits_hours(resource.working_hours or cal.business_hours, tz, start, end, holiday_dates(cal.holidays)):
            raise AppError("invalid_slot", "That time is outside opening hours.", status=422)
        external = await self.port.busy(start, end)
        if any(start < b_end and b_start < end for b_start, b_end in external):
            raise AppError("slot_taken", "That time was just booked.", status=409)
        return service, resource, start, end + self._buffer(service, cal)

    # ------------------------------------------------------------ book, reschedule, cancel
    async def book(self, slot_id: str, contact_id: uuid.UUID, idempotency_key: str, call_id: uuid.UUID | None = None,
                   notes: str = "", now: datetime | None = None) -> BookResult:
        existing = await self.s.scalar(select(Booking).where(Booking.idempotency_key == idempotency_key))
        if existing is not None:
            return BookResult(existing, created=False)
        if await self.s.get(Contact, contact_id) is None:
            raise not_found("contact")
        service, resource, start, end = await self._check_slot(SlotRef.decode(slot_id), now or datetime.now(UTC))
        booking = Booking(org_id=self.org_id, contact_id=contact_id, resource_id=resource.id, service_id=service.id,
                          call_id=call_id, starts_at=start, ends_at=end, idempotency_key=idempotency_key,
                          notes=notes, sync_status="local" if self.port.name == "builtin" else "pending_push")
        return await self._insert(booking)

    async def _insert(self, booking: Booking) -> BookResult:
        try:
            async with self.s.begin_nested():  # a SAVEPOINT: a refused insert leaves the transaction usable
                self.s.add(booking)
                await self.s.flush()
        except IntegrityError as exc:
            name = _constraint(exc)
            # The same request raced itself (a retry while the first try was still running): whichever rule
            # Postgres checked first, the winner carries our key, so return it instead of an error.
            first = await self.s.scalar(select(Booking).where(Booking.idempotency_key == booking.idempotency_key))
            if first is not None:
                return BookResult(first, created=False)
            if name == "no_overlap":
                raise AppError("slot_taken", "That time was just booked.", status=409) from exc
            raise
        return BookResult(booking, created=True)

    async def get_booking(self, booking_id: uuid.UUID, contact_id: uuid.UUID | None = None) -> Booking:
        booking = await self.s.get(Booking, booking_id)
        if booking is None or (contact_id is not None and booking.contact_id != contact_id):
            raise not_found("booking")  # someone else's booking looks exactly like a missing one
        return booking

    async def reschedule(self, booking_id: uuid.UUID, new_slot_id: str, idempotency_key: str,
                         contact_id: uuid.UUID | None = None, call_id: uuid.UUID | None = None,
                         now: datetime | None = None) -> BookResult:
        """Move a booking. The old row is cancelled first (so moving 30 minutes later on the same person works),
        then the new row goes in; if the new time is taken the error rolls the whole transaction back."""
        repeat = await self.s.scalar(select(Booking).where(Booking.idempotency_key == idempotency_key))
        if repeat is not None:
            return BookResult(repeat, created=False)
        old = await self.get_booking(booking_id, contact_id)
        if old.status == "cancelled":
            raise AppError("conflict", "That booking was already cancelled.", status=409)
        now = now or datetime.now(UTC)
        old.status, old.cancelled_at = "cancelled", now
        await self.s.flush()
        service, resource, start, end = await self._check_slot(SlotRef.decode(new_slot_id), now)
        new = Booking(org_id=self.org_id, contact_id=old.contact_id, resource_id=resource.id, service_id=service.id,
                      call_id=call_id or old.call_id, starts_at=start, ends_at=end, idempotency_key=idempotency_key,
                      notes=old.notes, rescheduled_from=old.id,
                      sync_status="local" if self.port.name == "builtin" else "pending_push")
        result = await self._insert(new)
        if old.external_ref:
            await self._remove_external(old.external_ref)
        return result

    async def cancel(self, booking_id: uuid.UUID, contact_id: uuid.UUID | None = None,
                     now: datetime | None = None) -> Booking:
        booking = await self.get_booking(booking_id, contact_id)
        if booking.status != "cancelled":
            booking.status, booking.cancelled_at = "cancelled", now or datetime.now(UTC)
            await self.s.flush()
            if booking.external_ref:
                await self._remove_external(booking.external_ref)
        return booking

    async def _remove_external(self, ref: str) -> None:
        try:
            await self.port.remove(ref)
        except Exception as exc:  # the local cancel stands; the external copy is cleaned up by hand
            log.warning("could not remove external booking %s: %s", ref, exc)

    async def upcoming(self, contact_id: uuid.UUID, now: datetime | None = None) -> list[Booking]:
        rows = await self.s.scalars(select(Booking).where(
            Booking.contact_id == contact_id, Booking.status == "confirmed",
            Booking.starts_at >= (now or datetime.now(UTC))).order_by(Booking.starts_at))
        return list(rows)


async def push_booking(org_id: uuid.UUID, booking_id: uuid.UUID, port: CalendarPort) -> str:
    """Copy one booking to the external calendar, after it is committed. Returns the new sync_status."""
    if port.name == "builtin":
        return "local"
    async with org_session(org_id) as s:
        booking = await s.get(Booking, booking_id, with_for_update={"skip_locked": True})
        if booking is None or booking.sync_status != "pending_push":
            return booking.sync_status if booking else "missing"
        service = await s.get(Service, booking.service_id)
        contact = await s.get(Contact, booking.contact_id)
        who = contact.name if contact else ""
        phone = contact.phone_e164 if contact else ""
        copy = BookingCopy(title=f"{service.name if service else 'Booking'}: {who}".strip(": "),
                           starts_at=booking.starts_at, ends_at=booking.ends_at,
                           description=f"Booked by Relay. Phone {phone}. {booking.notes}".strip())
        try:
            booking.external_ref = await port.push(copy)
            booking.sync_status = "pushed"
        except Exception as exc:
            log.warning("push of booking %s failed, will retry: %s", booking_id, exc)
        return booking.sync_status
