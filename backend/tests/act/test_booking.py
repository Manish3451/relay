"""Booking against the real Postgres: the database is the referee for double bookings and retries."""

from __future__ import annotations

import asyncio
from datetime import date, timedelta

import pytest
from sqlalchemy import func, select

from app.calendar.port import BookingCopy
from app.calendar.service import CalendarService, push_booking
from app.core.errors import AppError
from app.db.models import Booking, Contact, Service
from app.db.session import org_session
from tests.act.conftest import NOW, World

TUESDAY = date(2027, 1, 5)


async def first_slot(w: World, day: date = TUESDAY, index: int = 0) -> str:
    async with org_session(w.org_id) as s:
        cal = CalendarService(s, w.org_id)
        service = await s.get(Service, w.service_id)
        return (await cal.availability(service, day, now=NOW))[index].slot_id


async def book(w: World, slot: str, key: str, contact=None):
    async with org_session(w.org_id) as s:
        return await CalendarService(s, w.org_id).book(slot, contact or w.contact_id, key, now=NOW)


async def test_availability_from_db_respects_notice_and_resources(world: World) -> None:
    async with org_session(world.org_id) as s:
        service = await s.get(Service, world.service_id)
        today = await CalendarService(s, world.org_id).availability(service, None, now=NOW)
    # 09:00 now + 60 min notice: the first offered start is 10:00 New York, for both technicians.
    assert today[0].starts_at == NOW + timedelta(hours=1)
    assert {sl.resource_name for sl in today if sl.starts_at == today[0].starts_at} == {"A. Okafor", "B. Lindqvist"}


async def test_fifty_parallel_bookings_of_one_slot_make_one_booking(world: World) -> None:
    slot = await first_slot(world)
    async with org_session(world.org_id) as s:
        contacts = [Contact(org_id=world.org_id, name=f"C{i}", phone_e164=f"+1555010{i:04d}") for i in range(50)]
        s.add_all(contacts)
        await s.flush()
        ids = [c.id for c in contacts]

    async def attempt(i: int) -> str:
        try:
            await book(world, slot, f"key-{i}", ids[i])
            return "ok"
        except AppError as exc:
            return exc.code

    results = await asyncio.gather(*(attempt(i) for i in range(50)))
    assert results.count("ok") == 1 and results.count("slot_taken") == 49
    async with org_session(world.org_id) as s:
        assert await s.scalar(select(func.count()).select_from(Booking)) == 1


async def test_retry_with_same_key_returns_first_booking(world: World) -> None:
    slot = await first_slot(world)
    first = await book(world, slot, "same-key")
    again = await book(world, slot, "same-key")
    assert first.created and not again.created and first.booking.id == again.booking.id
    other = await first_slot(world, index=4)
    parallel = await asyncio.gather(*(book(world, other, "k2") for _ in range(5)))
    assert len({r.booking.id for r in parallel}) == 1


async def test_forged_slot_outside_hours_is_refused(world: World) -> None:
    from app.calendar.slots import SlotRef

    night = SlotRef(world.tech_a, NOW + timedelta(days=1, hours=12), world.service_id).encode()  # 21:00 NY
    with pytest.raises(AppError) as err:
        await book(world, night, "night")
    assert err.value.code == "invalid_slot"


async def test_reschedule_is_one_transaction(world: World) -> None:
    a, b = await first_slot(world, index=0), await first_slot(world, index=4)
    original = (await book(world, a, "orig")).booking
    async with org_session(world.org_id) as s:
        other = Contact(org_id=world.org_id, name="Other", phone_e164="+15550109999")
        s.add(other)
        await s.flush()
    await book(world, b, "other", other.id)
    # b is taken for one technician only: move onto the technician whose b slot is taken → refused, nothing changes
    with pytest.raises(AppError) as err:
        async with org_session(world.org_id) as s:
            await CalendarService(s, world.org_id).reschedule(original.id, b, "move-1", now=NOW)
    assert err.value.code == "slot_taken"
    async with org_session(world.org_id) as s:
        assert (await s.get(Booking, original.id)).status == "confirmed"
    later = await first_slot(world, index=8)
    async with org_session(world.org_id) as s:
        moved = await CalendarService(s, world.org_id).reschedule(original.id, later, "move-2", now=NOW)
    async with org_session(world.org_id) as s:
        assert (await s.get(Booking, original.id)).status == "cancelled"
        assert (await s.get(Booking, moved.booking.id)).rescheduled_from == original.id


async def test_cancel_only_own_booking(world: World) -> None:
    booking = (await book(world, await first_slot(world), "c1")).booking
    async with org_session(world.org_id) as s:
        stranger = Contact(org_id=world.org_id, name="X", phone_e164="+15550108888")
        s.add(stranger)
        await s.flush()
        with pytest.raises(AppError) as err:
            await CalendarService(s, world.org_id).cancel(booking.id, stranger.id)
    assert err.value.code == "not_found"
    async with org_session(world.org_id) as s:
        done = await CalendarService(s, world.org_id).cancel(booking.id, world.contact_id)
        assert done.status == "cancelled"
    await book(world, await first_slot(world), "c2")  # the freed slot can be booked again


class FlakyCalendar:
    name = "fake-external"

    def __init__(self, fail: bool):
        self.fail = fail
        self.pushed: list[BookingCopy] = []

    async def busy(self, start, end):
        return []

    async def push(self, booking: BookingCopy) -> str | None:
        if self.fail:
            raise RuntimeError("down")
        self.pushed.append(booking)
        return "ext-1"

    async def remove(self, ref: str) -> None:
        return None


@pytest.mark.parametrize("fail", [False, True])
async def test_external_push_after_commit(world: World, fail: bool) -> None:
    port = FlakyCalendar(fail)
    slot = await first_slot(world)
    async with org_session(world.org_id) as s:
        result = await CalendarService(s, world.org_id, port).book(slot, world.contact_id, "ext", now=NOW)
    assert result.booking.sync_status == "pending_push"
    status = await push_booking(world.org_id, result.booking.id, port)
    assert status == ("pending_push" if fail else "pushed")
    if not fail:
        assert port.pushed[0].title == "Boiler repair: Dana Reyes"
