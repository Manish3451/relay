"""Free-slot math: opening hours, buffers, notice, holidays, parts of the day, and daylight saving."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.calendar.availability import ResourceHours, SlotQuery, fits_hours, free_slots
from app.calendar.defaults import WEEKDAYS_9_TO_5
from app.calendar.slots import SlotRef
from app.core.errors import AppError

NY = ZoneInfo("America/New_York")
RES = ResourceHours(uuid.uuid4(), "Tech", WEEKDAYS_9_TO_5)


def query(day: date, **kw) -> SlotQuery:
    base = dict(tz=NY, days=[day], resources=[RES], duration=timedelta(minutes=60), buffer=timedelta(0),
                step=timedelta(minutes=30), earliest=datetime(2000, 1, 1, tzinfo=UTC),
                latest=datetime(2100, 1, 1, tzinfo=UTC))
    return SlotQuery(**(base | kw))


def test_weekday_has_hourly_slots_every_half_hour() -> None:
    slots = free_slots(query(date(2027, 1, 5)))
    starts = [s.starts_at.astimezone(NY).strftime("%H:%M") for s in slots]
    assert starts[0] == "09:00" and starts[-1] == "16:00" and len(starts) == 15


def test_weekend_and_holiday_are_closed() -> None:
    assert free_slots(query(date(2027, 1, 9))) == []
    assert free_slots(query(date(2027, 1, 5), holidays={date(2027, 1, 5)})) == []


def test_dst_keeps_local_opening_time() -> None:
    before = free_slots(query(date(2027, 3, 12)))[0].starts_at  # EST: UTC-5
    after = free_slots(query(date(2027, 3, 15)))[0].starts_at  # EDT: UTC-4
    assert before.astimezone(UTC).hour == 14 and after.astimezone(UTC).hour == 13
    assert before.astimezone(NY).hour == after.astimezone(NY).hour == 9


def test_booking_with_buffer_blocks_neighbours() -> None:
    day = date(2027, 1, 5)
    ten = datetime(2027, 1, 5, 15, tzinfo=UTC)  # 10:00 NY
    busy = {RES.id: [(ten, ten + timedelta(minutes=90))]}  # 1 h job + 30 min buffer
    starts = {s.starts_at.astimezone(NY).strftime("%H:%M") for s in free_slots(query(day, busy=busy))}
    assert "09:00" in starts and "09:30" not in starts and "11:00" not in starts and "11:30" in starts


def test_buffer_on_new_booking_must_fit_before_next() -> None:
    day = date(2027, 1, 5)
    eleven = datetime(2027, 1, 5, 16, tzinfo=UTC)
    busy = {RES.id: [(eleven, eleven + timedelta(hours=1))]}
    starts = {s.starts_at.astimezone(NY).strftime("%H:%M")
              for s in free_slots(query(day, busy=busy, buffer=timedelta(minutes=30)))}
    assert "09:30" in starts and "10:00" not in starts


def test_notice_part_of_day_and_external_busy() -> None:
    day = date(2027, 1, 5)
    earliest = datetime(2027, 1, 5, 17, tzinfo=UTC)  # 12:00 NY
    starts = [s.starts_at.astimezone(NY).hour for s in free_slots(query(day, earliest=earliest))]
    assert min(starts) == 12
    afternoon = free_slots(query(day, part="afternoon"))
    assert {s.starts_at.astimezone(NY).hour for s in afternoon} <= {12, 13, 14, 15, 16}
    two = datetime(2027, 1, 5, 19, tzinfo=UTC)
    ext = free_slots(query(day, external_busy=[(two, two + timedelta(hours=1))]))
    assert all(not (s.starts_at < two + timedelta(hours=1) and two < s.ends_at) for s in ext)


def test_fits_hours() -> None:
    nine = datetime(2027, 1, 5, 14, tzinfo=UTC)
    assert fits_hours(WEEKDAYS_9_TO_5, NY, nine, nine + timedelta(hours=1), set())
    assert not fits_hours(WEEKDAYS_9_TO_5, NY, nine - timedelta(minutes=30), nine + timedelta(minutes=30), set())
    assert not fits_hours(WEEKDAYS_9_TO_5, NY, nine + timedelta(hours=7, minutes=30), nine + timedelta(hours=8,
                                                                                                    minutes=30), set())


def test_slot_id_round_trip_and_garbage() -> None:
    ref = SlotRef(uuid.uuid4(), datetime(2027, 1, 5, 15, tzinfo=UTC), uuid.uuid4())
    assert SlotRef.decode(ref.encode()) == ref
    with pytest.raises(AppError):
        SlotRef.decode("not-a-slot")
