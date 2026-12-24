"""Every tool through DbToolExecutor: permissions per state, argument checks, database checks, and the log."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.calendar.port import UnavailableCalendar
from app.db.models import Booking, Contact, DncNumber, Message, ScheduledCall, ToolRun
from app.db.session import org_session
from app.tools.contract import ToolCall
from app.tools.executor import DbToolExecutor
from tests.act.conftest import NOW, World

RUN = DbToolExecutor()


async def call(w: World, name: str, args: dict | None = None, state: str = "act", **ctx_kw):
    ctx = ctx_kw.pop("ctx", None) or w.ctx(state, **ctx_kw)
    return await RUN.run(ctx, ToolCall(name, args or {})), ctx


async def runs(w: World) -> list[ToolRun]:
    async with org_session(w.org_id) as s:
        return list(await s.scalars(select(ToolRun).order_by(ToolRun.created_at)))


async def test_tool_not_allowed_in_state_is_refused_and_logged(world: World) -> None:
    result, _ = await call(world, "book_slot", {"slot_id": "x"}, state="greet")
    assert not result.ok and result.error == "not_allowed"
    logged = await runs(world)
    assert logged[0].tool == "book_slot" and logged[0].ok is False and logged[0].error == "not_allowed"


async def test_invalid_args(world: World) -> None:
    result, _ = await call(world, "check_availability", {"day": "next tuesday"}, state="collect")
    assert result.error == "invalid_args" and "day" in result.data["fields"]


async def test_find_and_create_contact_with_phone_checks(world: World) -> None:
    found, ctx = await call(world, "find_contact", {}, state="identify", contact=False)
    assert found.ok and found.data["found"] and ctx.contact_id == world.contact_id
    half, _ = await call(world, "create_contact", {"name": "Sam", "phone": "555 0142"}, state="identify",
                         contact=False)
    assert half.error == "invalid_phone"
    made, ctx = await call(world, "create_contact", {"name": "Sam Lee", "phone": "(555) 019-3344"},
                           state="identify", contact=False)
    assert made.ok and made.data["created"] and made.data["phone"] == "+15550193344" and ctx.contact_id
    again, _ = await call(world, "create_contact", {"name": "Sam", "phone": "+1 555 019 3344"}, state="identify",
                          contact=False)
    assert again.ok and not again.data["created"]
    upd, _ = await call(world, "update_contact", {"time_zone": "Mars/Base"}, state="identify")
    assert upd.error == "invalid"


async def test_check_book_and_double_booking_across_calls(world: World) -> None:
    avail, ctx = await call(world, "check_availability", {"service": "boiler", "day": "2027-01-05",
                                                          "time": "15:00"}, state="collect")
    assert avail.ok and avail.data["exact_match"] and avail.data["slots"][0]["label"].endswith("3 PM")
    slot = avail.data["slots"][0]["slot_id"]
    booked, _ = await call(world, "book_slot", {"slot_id": slot}, ctx=world.ctx("act", memory=ctx.memory))
    assert booked.ok and booked.data["booked"] and not booked.data["already_booked"]
    retry, _ = await call(world, "book_slot", {"slot_id": slot})
    assert retry.ok and retry.data["already_booked"] and retry.data["booking_id"] == booked.data["booking_id"]
    # A different call (new call id) asking for the very same slot id: Postgres refuses it.
    async with org_session(world.org_id) as s:
        from app.db.models import Call

        second = Call(org_id=world.org_id, agent_id=world.agent_id, direction="inbound", channel="simulated")
        s.add(second)
        await s.flush()
    other_ctx = world.ctx("act")
    other_ctx.call_id = second.id
    taken, _ = await call(world, "book_slot", {"slot_id": slot}, ctx=other_ctx)
    assert not taken.ok and taken.error == "slot_taken"
    logged = [r for r in await runs(world) if r.tool == "book_slot"]
    assert [r.ok for r in logged] == [True, True, False] and logged[0].idempotency_key == logged[1].idempotency_key


async def test_booking_needs_an_identified_caller(world: World) -> None:
    result, _ = await call(world, "book_slot", {"slot_id": "abc"}, contact=False)
    assert result.error == "no_contact"


async def test_unknown_service_lists_the_real_ones(world: World) -> None:
    result, _ = await call(world, "check_availability", {"service": "haircut"}, state="collect")
    assert result.error == "unknown_service" and result.data["services"] == ["Boiler repair"]


async def test_full_day_offers_next_available(world: World) -> None:
    result, _ = await call(world, "check_availability", {"day": "2027-01-09"}, state="collect")  # Saturday
    assert result.ok and result.data["slots"] == [] and result.data["next_available"]["label"].startswith("Mon")


async def test_calendar_down_is_unavailable(world: World) -> None:
    down = DbToolExecutor(calendar=UnavailableCalendar())
    result = await down.run(world.ctx("collect"), ToolCall("check_availability", {"day": "2027-01-05"}))
    assert not result.ok and result.error == "unavailable"


async def test_reschedule_cancel_and_find(world: World) -> None:
    avail, ctx = await call(world, "check_availability", {"day": "2027-01-05"}, state="collect")
    first, later = avail.data["slots"][0]["slot_id"], avail.data["slots"][3]["slot_id"]
    await call(world, "book_slot", {"slot_id": first})
    moved, _ = await call(world, "reschedule_booking", {"new_slot_id": later})
    assert moved.ok and moved.data["rescheduled"]
    listed, _ = await call(world, "find_bookings", state="collect")
    assert [b["booking_id"] for b in listed.data["bookings"]] == [moved.data["booking_id"]]
    cancelled, _ = await call(world, "cancel_booking", {})
    assert cancelled.ok and cancelled.data["status"] == "cancelled"
    none, _ = await call(world, "cancel_booking", {})
    assert none.error == "not_found"


async def test_confirmation_is_logged_not_sent_and_only_once(world: World) -> None:
    avail, _ = await call(world, "check_availability", {"day": "2027-01-05"}, state="collect")
    booked, ctx = await call(world, "book_slot", {"slot_id": avail.data["slots"][0]["slot_id"]})
    first, _ = await call(world, "send_confirmation", {}, ctx=world.ctx("act", memory=ctx.memory))
    second, _ = await call(world, "send_confirmation", {"booking_id": booked.data["booking_id"]})
    assert first.ok and first.data["status"] == "logged_not_sent" and second.data["already_sent"]
    async with org_session(world.org_id) as s:
        msgs = list(await s.scalars(select(Message)))
    assert len(msgs) == 1 and "Northfield Home Services" in msgs[0].body and msgs[0].to == "+15550142277"


async def test_transfer_inside_and_outside_hours(world: World) -> None:
    inside, _ = await call(world, "transfer_to_human", {"reason": "asked for a person"})
    assert inside.ok and inside.data["to"] == "+15550104400"
    late = world.ctx("act")
    late.now = NOW + timedelta(hours=10)  # 19:00 New York
    outside, _ = await call(world, "transfer_to_human", {"reason": "asked"}, ctx=late)
    assert outside.error == "outside_hours" and outside.data["take_message"]
    if "take_message" not in world.spec.flow.any_tools:
        world.spec.flow.any_tools.append("take_message")
    msg, _ = await call(world, "take_message", {"message": "Please call about the quote", "callback_number": "12"})
    assert msg.error == "invalid_phone"
    msg, _ = await call(world, "take_message", {"message": "Please call about the quote"})
    assert msg.ok
    async with org_session(world.org_id) as s:
        assert "Please call about the quote" in (await s.get(Contact, world.contact_id)).notes


async def test_callback_is_moved_into_calling_hours_and_changes_of_mind_move_it(world: World) -> None:
    late = datetime(2027, 1, 4, 22, 30)  # 22:30 local (no offset): after calling hours end at 20:00
    result, _ = await call(world, "schedule_callback", {"when": late.isoformat()})
    assert result.ok and result.data["moved"] and result.data["reasons"] == ["outside_calling_hours"]
    assert result.data["label"].startswith("Tue 05 Jan, 9 AM")
    five = datetime(2027, 1, 4, 17, 0)
    again, _ = await call(world, "schedule_callback", {"when": five.isoformat()})
    assert again.ok and not again.data["moved"] and again.data["scheduled_call_id"] == result.data["scheduled_call_id"]
    async with org_session(world.org_id) as s:
        rows = list(await s.scalars(select(ScheduledCall)))
    assert len(rows) == 1 and rows[0].due_at == datetime(2027, 1, 4, 22, 0, tzinfo=UTC)


async def test_callback_to_dnc_number_is_refused(world: World) -> None:
    async with org_session(world.org_id) as s:
        s.add(DncNumber(org_id=world.org_id, phone_e164="+15550142277"))
    result, _ = await call(world, "schedule_callback", {"when": "2027-01-04T17:00:00"})
    assert result.error == "blocked" and result.data["reasons"][0] == "dnc"


async def test_end_call_and_knowledge(world: World) -> None:
    bad, _ = await call(world, "end_call", {"outcome": "voicemail"})
    assert bad.error == "invalid_outcome"
    ok, ctx = await call(world, "end_call", {"outcome": "booked"})
    assert ok.ok and ctx.memory["ended"] == "booked"
    kb, _ = await call(world, "search_knowledge", {"query": "do you charge for a callout"}, state="greet")
    assert kb.ok and kb.data["hits"] == []


async def test_schemas_are_openai_functions(world: World) -> None:
    schemas = RUN.schemas(world.spec.flow.tools_for("collect"))
    names = {s["function"]["name"] for s in schemas}
    assert "check_availability" in names and "book_slot" not in names
    params = next(s for s in schemas if s["function"]["name"] == "check_availability")["function"]["parameters"]
    assert set(params["properties"]) == {"service", "day", "part_of_day", "days", "time"}


async def test_bookings_land_in_db_with_call_id(world: World) -> None:
    avail, _ = await call(world, "check_availability", {"day": "2027-01-06"}, state="collect")
    await call(world, "book_slot", {"slot_id": avail.data["slots"][0]["slot_id"]})
    async with org_session(world.org_id) as s:
        b = await s.scalar(select(Booking))
    assert b.call_id == world.call_id and b.ends_at - b.starts_at == timedelta(hours=1)
