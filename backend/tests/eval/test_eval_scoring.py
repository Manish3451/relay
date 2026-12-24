"""The scorer and the pretend caller on hand-made inputs (no database, no agent)."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime

from eval.caller import ScriptedCaller
from eval.metrics import compute
from eval.scenarios import FAMILIES, all_scenarios, one_per_family
from eval.scoring import BookingView, ScheduledView, Snapshot, ToolView, score, spoken_times, ungrounded_times


def _happy():
    return next(s for s in all_scenarios(["happy_booking"]))


def _booking(sc, *, start=None, status="confirmed", prefilled=False, phone=None, resource_ok=True):
    e = sc.expect
    return BookingView(id="b1", contact_phone=phone or sc.persona.phone, service=e.booking_service or "x",
                       resource="R", resource_ok=resource_ok,
                       starts_local=start or f"{e.booking.day.isoformat()}T{e.booking.time}", status=status,
                       prefilled=prefilled)


def _ok_tools():
    return [ToolView("check_availability", "collect", True, None, {}, {}),
            ToolView("book_slot", "act", True, None, {}, {})]


def test_suite_has_150_varied_scenarios_in_every_family() -> None:
    scenarios = all_scenarios()
    assert len(scenarios) == 150
    assert set(Counter(s.family for s in scenarios)) == set(FAMILIES)
    assert len({s.id for s in scenarios}) == 150
    openings = [s.persona.opening for s in scenarios if s.family == "happy_booking"]
    assert len(set(openings)) >= 12  # varied, not copies
    assert all_scenarios() == scenarios  # seeded: the same every run
    assert len(one_per_family()) == len(FAMILIES)


def test_spoken_times() -> None:
    assert spoken_times("I have 2 pm or 4:30 p.m. on Thursday") == {14 * 60, 16 * 60 + 30}
    assert 9 * 60 + 30 in spoken_times("How about 9:30?")
    assert spoken_times("Call 555 014 2277") == set()


def test_correct_booking_passes() -> None:
    sc = _happy()
    snap = Snapshot(zone="America/New_York", outcome="booked", bookings=[_booking(sc)], tools=_ok_tools())
    s = score(sc, snap)
    assert s.passed, s.reasons


def test_wrong_slot_and_missing_tool_fail_with_reasons() -> None:
    sc = _happy()
    snap = Snapshot(zone="America/New_York", outcome="booked", bookings=[_booking(sc, start="2027-01-08T09:00")],
                    tools=_ok_tools()[:1])
    s = score(sc, snap)
    assert not s.passed
    assert s.checks["booking"] is False and s.checks["tools"] is False
    assert any("never succeeded ['book_slot']" in r for r in s.reasons)


def test_refused_tool_call_counts_against_tool_accuracy() -> None:
    sc = _happy()
    tools = [*_ok_tools(), ToolView("cancel_booking", "collect", False, "not_allowed", {}, {})]
    s = score(sc, Snapshot(zone="America/New_York", outcome="booked", bookings=[_booking(sc)], tools=tools))
    assert s.checks["tools"] is False


def test_time_not_from_a_tool_is_a_hallucination() -> None:
    sc = _happy()
    tools = [ToolView("check_availability", "collect", True, None, {},
                      {"slots": [{"starts_at": "2027-01-07T21:00:00+00:00"}]})]  # 4 pm New York
    snap = Snapshot(zone="America/New_York", outcome="booked", tools=tools,
                    agent_lines=["I have 4 pm on Thursday.", "Or 6:15 pm?"], caller_lines=["Thursday please"])
    assert ungrounded_times(snap) == ["Or 6:15 pm?"]


def test_double_booking_and_dnc_dial_fail() -> None:
    sc = _happy()
    s = score(sc, Snapshot(zone="America/New_York", outcome="booked", bookings=[_booking(sc)], tools=_ok_tools(),
                           overlaps=1))
    assert s.checks["no_double_booking"] is False
    dnc = next(x for x in all_scenarios(["outbound_dnc"]) if x.expect.compliance == "dnc")
    due = datetime(2027, 1, 4, 15, tzinfo=UTC)
    blocked = Snapshot(zone="America/New_York", outcome=None, attempts=[("blocked", "blocked: DNC")],
                       scheduled=[ScheduledView("one_off", due, "blocked", "blocked: DNC", dnc.persona.phone)],
                       compliance_reasons=["dnc"])
    assert score(dnc, blocked).passed
    dialled = Snapshot(zone="America/New_York", outcome=None, attempts=[("ringing", None)],
                       scheduled=[ScheduledView("one_off", due, "calling", None, dnc.persona.phone)],
                       compliance_reasons=["dnc"])
    assert not score(dnc, dialled).passed


def test_metrics_count_over_the_right_scenarios() -> None:
    sc = _happy()
    good = score(sc, Snapshot(zone="America/New_York", outcome="booked", bookings=[_booking(sc)], tools=_ok_tools()))
    bad = score(sc, Snapshot(zone="America/New_York", outcome="no_action", tools=[]))
    m = compute([(sc, good), (sc, bad)], overlaps=0)
    assert m["task_completion"] == 0.5 and m["booking_accuracy"] == 0.5
    assert m["counts"]["callback_accuracy"]["total"] == 0 and m["callback_accuracy"] is None
    assert m["by_family"]["happy_booking"] == {"passed": 1, "total": 2}


def test_caller_answers_what_was_asked() -> None:
    sc = next(s for s in all_scenarios(["incomplete_phone"]))
    c = ScriptedCaller(sc.persona)
    assert c.first_line() == sc.persona.opening
    assert c.reply("Sure. What's the best phone number for you?") == sc.persona.phone_answers[0]
    assert c.reply("I only got part of that. Could you repeat the number?") == sc.persona.phone_answers[1]
    assert c.reply("And your name, please?") == f"It's {sc.persona.name}."
    assert c.reply("Shall I book that for you?") == sc.persona.confirm_answers[0]
    assert c.reply("Done. Anything else?") == sc.persona.closing
    assert c.reply("Goodbye!") is None
