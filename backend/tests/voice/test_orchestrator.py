"""Scripted calls through the orchestrator + rule brain, on the in-memory tool layer (fakes.py)."""

from __future__ import annotations

import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from app.agents.templates import spec_for
from app.schemas.agent_spec import AgentSpec
from app.tools.contract import ToolCall, ToolContext
from app.voice.brains.base import BrainView, Decision
from app.voice.brains.rules import RuleBrain
from app.voice.orchestrator import NO_ONE, TRANSFERRED, Conversation
from app.voice.recorder import MemoryRecorder
from tests.voice.fakes import FakeTools, week_slots

TZ = ZoneInfo("America/New_York")
NOW = datetime(2026, 12, 21, 9, 0, tzinfo=TZ)  # a Monday morning


def make(tools: FakeTools | None = None, spec: AgentSpec | None = None, brain=None, **kw) -> Conversation:
    spec = spec or spec_for("booking", "Northfield Home Services")
    tools = tools or FakeTools(week_slots(NOW.replace(hour=0)))
    ctx = ToolContext(org_id=uuid.uuid4(), call_id=None, spec=spec, state="greet")
    return Conversation(spec=spec, tools=tools, brain=brain or RuleBrain(), ctx=ctx, tz=TZ, services=["Repair"],
                        recorder=MemoryRecorder(), clock=lambda: NOW, **kw)


async def talk(conv: Conversation, *lines: str) -> list[str]:
    out = [(await conv.start()).text]
    for line in lines:
        out.append((await conv.user(line)).text)
    return out


async def test_opening_has_the_disclosure() -> None:
    conv = make()
    reply = await conv.start()
    assert reply.text.startswith("Hi, this is Ava, an automated assistant for Northfield Home Services.")
    assert reply.state == "greet"


async def test_done_means_booking_with_change_of_mind_and_phone_in_two_pieces() -> None:
    tools = FakeTools(week_slots(NOW.replace(hour=0)))
    conv = make(tools)
    said = await talk(conv, "Can someone fix my boiler Thursday afternoon?", "Four thirty",
                      "Actually, make it Friday", "the first one", "I'm Dana Lee, my number is 555 014", "2277",
                      "yes", "no thanks, bye")
    assert "4:30 pm" in said[1]
    assert "Friday" in said[3]
    assert "rest of the digits" in said[5]
    assert "555 014 2277" in said[6]
    assert conv.outcome == "booked"
    [booking] = [b for b in tools.bookings if b["status"] == "confirmed"]
    assert booking["starts_at"].startswith("2026-12-25T09:00")  # Friday, the first slot offered
    assert [c.name for c in tools.calls].count("book_slot") == 1


async def test_second_caller_is_told_the_slot_is_taken() -> None:
    tools = FakeTools(week_slots(NOW.replace(hour=0)))
    await talk(make(tools), "Book me Friday at 2 pm", "Ana Ruiz 555 222 3333", "yes", "bye")
    conv = make(tools)
    said = await talk(conv, "Do you have Friday at 2 pm?")
    assert said[1].startswith("2 pm isn't open.")
    assert "2 pm on" not in said[1].replace("2 pm isn't", "")


async def test_slot_taken_at_booking_time_offers_another() -> None:
    tools = FakeTools(week_slots(NOW.replace(hour=0)))
    conv = make(tools)
    await talk(conv, "Friday at 2 pm", "Ana Ruiz 555 222 3333")
    tools.bookings.append({"booking_id": "x", "starts_at": "2026-12-25T14:00:00-05:00", "status": "confirmed",
                           "contact_id": "other"})  # someone else books it first
    reply = await conv.user("yes")
    assert "just taken" in reply.text
    assert conv.outcome is None


async def test_tool_outside_its_state_is_refused_and_logged() -> None:
    class Rogue:
        name = "rogue"

        async def decide(self, view: BrainView) -> Decision:
            if view.starting:
                return Decision(say="Hello.")
            if not view.results:
                return Decision(tool_calls=[ToolCall("book_slot", {"slot_id": "s-1"})])  # still in greet
            return Decision(say="Okay.")

        def interrupted(self, scratch, heard) -> None:
            return None

    tools = FakeTools(week_slots(NOW.replace(hour=0)))
    conv = make(tools, brain=Rogue())
    await conv.start()
    reply = await conv.user("book anything")
    [event] = reply.tool_results
    assert event.result.error == "not_allowed"
    assert tools.calls == []  # never reached the tool layer
    assert conv.recorder.tools[0].result.error == "not_allowed"


async def test_two_failed_turns_hand_over() -> None:
    conv = make()
    said = await talk(conv, "blah", "mmm grr")
    assert said[-1] == TRANSFERRED
    assert conv.outcome == "transferred"


async def test_calendar_down_takes_a_message_when_nobody_can_answer() -> None:
    tools = FakeTools(week_slots(NOW.replace(hour=0)), down={"check_availability"}, transfer_ok=False)
    conv = make(tools)
    await conv.start()
    first = await conv.user("I need a repair tomorrow")
    last = await conv.user("Please call me, my boiler is leaking")
    assert NO_ONE in first.text
    assert conv.outcome == "message_taken"
    [taken] = last.tool_results
    assert taken.name == "take_message" and taken.result.ok
    assert any(c.name == "take_message" and c.args["message"].startswith("Please call me") for c in tools.calls)


async def test_asks_for_a_person() -> None:
    conv = make()
    said = await talk(conv, "can I talk to a real person")
    assert said[-1] == TRANSFERRED


async def test_off_topic_answer_quotes_the_knowledge_base() -> None:
    passage = "Estimates are free for jobs over 200 dollars."
    conv = make(FakeTools(week_slots(NOW.replace(hour=0)), knowledge={"estimate": passage}))
    said = await talk(conv, "Do you charge for an estimate?", "sorry?")
    assert said[1].startswith(passage)
    assert said[2] == said[1]  # "sorry?" repeats the last line


async def test_unknown_question_says_it_does_not_know() -> None:
    said = await talk(make(), "Do you have parking at the office?")
    assert "don't have that information" in said[1]


async def test_callback_after_five_in_the_same_sentence() -> None:
    tools = FakeTools(week_slots(NOW.replace(hour=0)))
    conv = make(tools)
    await talk(conv, "Can you call me back after 5?", "Bo Chen, 555 333 4444", "no")
    [call] = [c for c in tools.calls if c.name == "schedule_callback"]
    assert call.args["when"] == "2026-12-21T17:00:00"  # wall clock, read in the contact's zone by the tool
    assert conv.outcome == "callback_scheduled"


async def test_reschedule_moves_the_booking_never_books_twice() -> None:
    tools = FakeTools(week_slots(NOW.replace(hour=0)))
    await talk(make(tools), "Book Friday at 2 pm", "Dana Lee 555 014 2277", "yes", "bye")
    conv = make(tools)
    await talk(conv, "I need to change it", "555 014 2277", "Wednesday", "the first one", "yes", "no")
    names = [c.name for c in tools.calls]
    assert names.count("book_slot") == 1 and names.count("reschedule_booking") == 1
    live = [b for b in tools.bookings if b["status"] == "confirmed"]
    assert len(live) == 1 and live[0]["starts_at"].startswith("2026-12-23T09:00")
    assert conv.outcome == "rescheduled"


async def test_cancel() -> None:
    tools = FakeTools(week_slots(NOW.replace(hour=0)))
    await talk(make(tools), "Book Friday at 2 pm", "Dana Lee 555 014 2277", "yes", "bye")
    conv = make(tools)
    await talk(conv, "I want to cancel my booking", "555 014 2277", "yes", "that's all")
    assert conv.outcome == "cancelled"
    assert all(b["status"] == "cancelled" for b in tools.bookings)


async def test_wrong_number_ends_the_call() -> None:
    conv = make()
    await talk(conv, "sorry, wrong number")
    assert conv.ended and conv.outcome == "wrong_number"


async def test_outbound_reminder_confirmed_and_voicemail() -> None:
    spec = spec_for("reminder", "Northfield")
    conv = make(spec=spec, direction="outbound", purpose="your Repair appointment tomorrow at 9 am")
    said = await talk(conv, "Yes, that's fine")
    assert "calling about your Repair appointment" in said[0]
    assert conv.outcome == "info_given"
    conv = make(spec=spec, direction="outbound", purpose="your appointment")
    await talk(conv, "You've reached Dana, please leave a message after the tone")
    assert conv.outcome == "voicemail"


async def test_barge_in_keeps_only_what_was_heard() -> None:
    conv = make()
    await conv.start()
    await conv.user("Thursday afternoon please")
    await conv.barge_in("I have 2 pm,")
    agent_lines = [m.text for m in conv.history if m.role == "agent"]
    assert agent_lines[-1] == "I have 2 pm,"
    assert conv.recorder.turns[-1].interrupted and conv.recorder.turns[-1].heard_text == "I have 2 pm,"


async def test_ungrounded_time_is_never_spoken() -> None:
    class Liar:
        name = "liar"

        async def decide(self, view: BrainView) -> Decision:
            if view.starting:
                return Decision(say="Hello.")
            return Decision(say="Sure. I have 3 pm on Friday. Want it?")

        def interrupted(self, scratch, heard) -> None:
            return None

    conv = make(brain=Liar())
    await conv.start()
    reply = await conv.user("anything Friday?")
    assert "3 pm" not in reply.text
    assert reply.guard_notes == ["dropped ungrounded time 15:00"]


async def test_outcome_outside_the_agent_list_is_replaced() -> None:
    class Bad:
        name = "bad"

        async def decide(self, view: BrainView) -> Decision:
            if view.starting:
                return Decision(say="Hello.")
            return Decision(say="Bye.", end="booked")

        def interrupted(self, scratch, heard) -> None:
            return None

    spec = spec_for("support", "X")
    spec.outcomes = ["info_given", "no_action"]
    conv = make(spec=spec, brain=Bad())
    await talk(conv, "bye")
    assert conv.outcome == "no_action"


async def test_hang_up_mid_call_records_the_best_outcome() -> None:
    conv = make()
    await talk(conv, "Do you have anything Friday?")
    await conv.hang_up()
    assert conv.ended and conv.recorder.outcome == "no_action"


def _salon(tools: FakeTools | None = None) -> Conversation:
    spec = spec_for("booking", "Kim's Salon")
    tools = tools or FakeTools(week_slots(NOW.replace(hour=0)))
    ctx = ToolContext(org_id=uuid.uuid4(), call_id=None, spec=spec, state="greet")
    return Conversation(spec=spec, tools=tools, brain=RuleBrain(), ctx=ctx, tz=TZ, services=["Haircut", "Colour"],
                        recorder=MemoryRecorder(), clock=lambda: NOW)


async def test_cutting_in_keeps_the_chosen_service() -> None:
    conv = _salon()
    await talk(conv, "I'd like to book a colour", "Sorry to cut in, Friday at 1:00 pm please.")
    asks = [e.args for e in conv.events if e.name == "check_availability"]
    assert asks and all(a["service"] == "Colour" for a in asks)


async def test_question_with_a_service_word_goes_to_the_knowledge_base() -> None:
    passage = "We use organic products from a local supplier."
    conv = _salon(FakeTools(week_slots(NOW.replace(hour=0)), knowledge={"products": passage}))
    said = await talk(conv, "Which hair products do you use?")
    assert [e.name for e in conv.events] == ["search_knowledge"]
    assert said[1].startswith(passage)


def test_the_disclosure_uses_the_agents_name_or_none() -> None:
    from app.agents.templates import spec_for

    spec = spec_for("booking", "Sunrise Dental")
    spec.persona_name = "Maya"
    assert spec.disclosure().startswith("Hi, this is Maya, an automated assistant for Sunrise Dental.")
    spec.persona_name = "  "
    assert spec.disclosure().startswith("Hi, this is an automated assistant for Sunrise Dental.")


async def test_a_hello_gets_a_hello_not_a_sorry() -> None:
    # A real call (2027-01-01): the caller said "hello" after the greeting and heard "Sorry, I didn't quite get that."
    said = await talk(make(), "hello", "Hello? Are you there?", "hi there")
    assert said[1] == "Hi there! How can I help you today?"
    assert said[2] == "Yes, I can hear you. How can I help you today?"
    assert said[3].startswith("Hi there!")
    assert not any("didn't" in s for s in said)


async def test_hello_with_a_request_is_read_as_the_request() -> None:
    said = await talk(make(), "hello, can someone fix my boiler Thursday afternoon?")
    assert "Hi there!" not in said[1]
    assert "Thursday" in said[1]


class _BrokenLLM:
    name = "openrouter"

    async def decide(self, view: BrainView) -> Decision:
        raise RuntimeError("spent $0.50 of the $0.50 cap")


async def test_a_failing_llm_brain_never_drops_the_call() -> None:
    conv = make(brain=_BrokenLLM())
    said = await talk(conv, "hello")
    assert said[0].startswith("Hi, this is Ava")       # the opening still plays
    assert said[1] == "Hi there! How can I help you today?"  # the rule brain answered
    assert conv.brain_fallback == "RuntimeError"
