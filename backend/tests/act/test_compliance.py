"""The compliance guard: every reason a call must not be dialled, judged in the contact's own time zone."""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from app.calendar.defaults import CALLING_HOURS
from app.db.models import CalendarSettings, Contact, DncNumber
from app.db.session import org_session
from app.scheduler.compliance import check_outbound, next_allowed
from tests.act.conftest import World

NY = ZoneInfo("America/New_York")
MON_NOON_NY = datetime(2027, 1, 4, 17, tzinfo=UTC)


async def verdict(w: World, at: datetime, **contact_kw):
    async with org_session(w.org_id) as s:
        contact = await s.get(Contact, w.contact_id)
        for k, v in contact_kw.items():
            setattr(contact, k, v)
        return await check_outbound(s, w.org_id, contact, at)


async def test_allowed(world: World) -> None:
    assert (await verdict(world, MON_NOON_NY)).allowed


async def test_dnc_is_hard(world: World) -> None:
    async with org_session(world.org_id) as s:
        s.add(DncNumber(org_id=world.org_id, phone_e164="+15550142277", reason="asked"))
    v = await verdict(world, MON_NOON_NY)
    assert not v.allowed and v.reasons == ["dnc"] and v.next_allowed_at is None
    assert v.blocked_text() == "blocked: DNC"


async def test_no_consent_is_hard(world: World) -> None:
    v = await verdict(world, MON_NOON_NY, consent_outbound=False)
    assert v.reasons == ["no_consent"] and v.next_allowed_at is None


@pytest.mark.parametrize("at, expected", [
    (datetime(2027, 1, 5, 2, tzinfo=UTC), datetime(2027, 1, 5, 14, tzinfo=UTC)),   # 21:00 Mon NY → Tue 9:00
    (datetime(2027, 1, 10, 17, tzinfo=UTC), datetime(2027, 1, 11, 14, tzinfo=UTC)),  # Sunday → Monday 9:00
])
async def test_outside_hours_is_soft_with_next_time(world: World, at: datetime, expected: datetime) -> None:
    v = await verdict(world, at)
    assert v.reasons == ["outside_calling_hours"] and v.next_allowed_at == expected


async def test_contact_zone_decides(world: World) -> None:
    # 12:00 in New York is 17:00 in London: allowed; 19:30 NY is 00:30 London: not allowed.
    assert (await verdict(world, MON_NOON_NY, time_zone="Europe/London")).allowed
    late = await verdict(world, datetime(2027, 1, 5, 0, 30, tzinfo=UTC), time_zone="Europe/London")
    assert late.reasons == ["outside_calling_hours"]


async def test_holiday(world: World) -> None:
    async with org_session(world.org_id) as s:
        (await s.get(CalendarSettings, world.org_id)).holidays = ["2027-01-04"]
    v = await verdict(world, MON_NOON_NY)
    assert v.reasons == ["holiday"] and v.next_allowed_at == datetime(2027, 1, 5, 14, tzinfo=UTC)


async def test_hard_and_soft_together_report_both(world: World) -> None:
    v = await verdict(world, datetime(2027, 1, 5, 2, tzinfo=UTC), consent_outbound=False)
    assert v.reasons == ["no_consent", "outside_calling_hours"] and v.next_allowed_at is None


def test_next_allowed_none_when_no_days() -> None:
    assert next_allowed(MON_NOON_NY, NY, CALLING_HOURS | {"days": []}, set()) is None
