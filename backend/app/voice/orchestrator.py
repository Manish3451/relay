"""The orchestrator: one conversation, driven by a brain, held to the agent's flow by code.

    caller words ─► Conversation.user(text)
                        │  step 0..MAX_STEPS:  brain.decide(view) ─► Decision
                        │      next_state?  → moved only to a state of the flow (or transfer / off_topic)
                        │      tool_calls?  → each checked: allowed in THIS state? else refused (not run, logged)
                        │                     run by the ToolExecutor (the database checks the action)
                        │                     "unavailable" (calendar down…) → hand over to a person
                        │      say?         → times checked against tool results (grounding.py), then spoken
                        │      end?         → outcome must be one of the agent's outcomes
                        └► Reply(text, state, tool_results, ended, outcome)

Guardrails that hold whatever the brain is (rules or an LLM), because they live here, not in a prompt:
    * a tool outside the current state is never run
    * after spec.max_failed_tries turns in a row that gave nothing usable → transfer to a person
    * a tool that is down → transfer (or take a message when nobody can take the call)
    * no clock time is spoken that no tool returned and the caller did not say
    * the AI disclosure line opens every call (spec.disclosure(); an agent cannot remove it)
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.schemas.agent_spec import AgentSpec
from app.tools.contract import ToolCall, ToolContext, ToolExecutor, ToolResult
from app.voice import grounding
from app.voice.brains.base import Brain, BrainView, Decision, Message, ToolEvent
from app.voice.recorder import MemoryRecorder, Recorder

log = logging.getLogger(__name__)

MAX_STEPS = 6  # brain → tools rounds per caller turn; more means the brain is stuck
SPECIAL_STATES = ("transfer", "off_topic")
# Facts about the line, not goals an agent chooses: always accepted (the scheduler retries voicemail).
PLATFORM_OUTCOMES = ("voicemail", "wrong_number", "transferred", "failed")
TRANSFERRED = "Connecting you to a person now. Please hold."
NO_ONE = ("No one is available to take your call right now. I can take a message: what would you like us to "
          "know?")
MESSAGE_TAKEN = "Thank you. I've passed your message on, and someone will get back to you. Goodbye."
STUCK = "I'm having trouble with that."
UNGROUNDED = "Let me check what's actually open. What day works for you?"


@dataclass
class Reply:
    text: str
    state: str
    tool_results: list[ToolEvent] = field(default_factory=list)
    ended: bool = False
    outcome: str | None = None
    turn_idx: int | None = None  # the agent turn's idx in the recorder (for latency updates)
    llm_ms: int = 0  # time in the brain, all steps
    tool_ms: int = 0  # time in tools, all steps
    understood: bool = True
    guard_notes: list[str] = field(default_factory=list)  # e.g. "dropped ungrounded time 15:00"


def utc_now() -> datetime:
    return datetime.now(UTC)


class Conversation:
    """One call's dialogue. Text in, text out: the speech session (session.py) wraps it with audio, the eval drives
    it with scripted callers. It never touches audio or sockets."""

    def __init__(
        self,
        *,
        spec: AgentSpec,
        tools: ToolExecutor,
        brain: Brain,
        ctx: ToolContext,
        tz: ZoneInfo,
        services: list[str] | None = None,
        recorder: Recorder | None = None,
        clock: Callable[[], datetime] = utc_now,
        direction: str = "inbound",
        purpose: str = "",
        max_steps: int = MAX_STEPS,
    ):
        self.spec, self.tools, self.brain, self.ctx, self.tz = spec, tools, brain, ctx, tz
        self.services = services or []
        self.recorder: Recorder = recorder or MemoryRecorder(call_id=ctx.call_id)
        self.clock, self.direction, self.purpose, self.max_steps = clock, direction, purpose, max_steps
        self.state = spec.flow.states[0].name
        self.history: list[Message] = []
        self.events: list[ToolEvent] = []
        self.scratch: dict[str, Any] = {}
        self.ended = False
        self.outcome: str | None = None
        self.failed_in_a_row = 0
        self.taking_message = False
        self._last_agent_idx: int | None = None
        self._state_names = {s.name for s in spec.flow.states}
        self.brain_fallback: str | None = None  # why the LLM brain was replaced mid-call, if it was

    async def _decide(self, view: BrainView) -> Decision:
        """Ask the brain. If the LLM brain fails (network, provider down, spending cap reached), the call is never
        dropped: the free rule brain takes over for the rest of this call."""
        try:
            return await self.brain.decide(view)
        except Exception as exc:  # noqa: BLE001 - any brain failure: keep the caller on the line
            from app.voice.brains.rules import RuleBrain

            if isinstance(self.brain, RuleBrain):
                raise
            log.warning("brain %s failed (%s): the rule brain takes over this call", self.brain.name,
                        type(exc).__name__)
            self.brain_fallback = type(exc).__name__
            self.brain = RuleBrain()
            return await self.brain.decide(view)

    # ------------------------------------------------------------ the three things a session can do
    async def start(self) -> Reply:
        """The call connects: the disclosure line, then the agent's opening."""
        await self.recorder.begin()
        await self.recorder.state_changed(self.state)
        t = time.perf_counter()
        decision = await self._decide(self._view(user_text=None, results=[], step=0, starting=True))
        llm_ms = _ms(t)
        await self._move(decision.next_state)
        text = f"{self.spec.disclosure()} {decision.say}".strip()
        return await self._finish_turn(text, [], llm_ms, 0, True, None)

    async def user(self, text: str) -> Reply:
        """The caller said `text` (a final transcript). Returns what the agent says back."""
        if self.ended:
            return Reply("", self.state, ended=True, outcome=self.outcome)
        text = " ".join(text.split())
        self.history.append(Message("caller", text))
        await self.recorder.turn("caller", text, self.state)
        if self.taking_message:
            return await self._take_message(text)

        events: list[ToolEvent] = []
        llm_ms = tool_ms = 0
        results: list[ToolEvent] = []
        understood = True
        for step in range(self.max_steps):
            t = time.perf_counter()
            decision = await self._decide(self._view(text if step == 0 else None, results, step))
            llm_ms += _ms(t)
            if step == 0:
                understood = decision.understood
            elif not decision.understood:
                understood = False
            await self._move(decision.next_state)
            if decision.tool_calls:
                t = time.perf_counter()
                results = [await self._run_tool(call) for call in decision.tool_calls]
                tool_ms += _ms(t)
                events.extend(results)
                override = await self._after_tools(results)
                if override is not None:
                    return await self._finish_turn(override.text, events, llm_ms, tool_ms, True, override.outcome)
                continue
            return await self._speak(decision, events, llm_ms, tool_ms, understood)
        reply = await self._handover(f"no answer after {self.max_steps} steps", events)
        return await self._finish_turn(f"{STUCK} {reply.text}", reply.tool_results, llm_ms, tool_ms, False,
                                       reply.outcome)

    async def barge_in(self, heard_text: str) -> None:
        """The caller talked over the agent: keep in the history only what they actually heard."""
        for msg in reversed(self.history):
            if msg.role == "agent":
                msg.text = heard_text
                break
        self.brain.interrupted(self.scratch, heard_text)
        if self._last_agent_idx is not None:
            await self.recorder.interrupted(self._last_agent_idx, heard_text)

    async def hang_up(self) -> None:
        """The caller hung up (or the line dropped) before the agent ended the call."""
        if not self.ended:
            await self._end(self._best_outcome())

    # ------------------------------------------------------------ inside a turn
    async def _speak(self, decision: Decision, events: list[ToolEvent], llm_ms: int, tool_ms: int,
                     understood: bool) -> Reply:
        notes: list[str] = []
        text = decision.say.strip()
        if text:
            known = set()
            for ev in self.events:
                known |= grounding.times_in_data(ev.result.data, self.tz)
            known |= grounding.times_in_words(m.text for m in self.history if m.role == "caller")
            grounded, bad = grounding.ground(text, known)
            if bad:
                notes = [f"dropped ungrounded time {h:02d}:{m:02d}" for h, m in bad]
                text = grounded or UNGROUNDED
        if not understood:
            self.failed_in_a_row += 1
            if self.failed_in_a_row >= self.spec.max_failed_tries:
                reply = await self._handover("could not understand the caller", events)
                return await self._finish_turn(reply.text, events + reply.tool_results, llm_ms, tool_ms, False,
                                               reply.outcome)
        else:
            self.failed_in_a_row = 0
        outcome = None
        if decision.end:
            outcome = decision.end if decision.end in (*self.spec.outcomes, *PLATFORM_OUTCOMES) else (
                "no_action" if "no_action" in self.spec.outcomes else self.spec.outcomes[0])
            if outcome != decision.end:
                notes.append(f"outcome {decision.end!r} is not one of this agent's; used {outcome!r}")
        reply = await self._finish_turn(text, events, llm_ms, tool_ms, understood, outcome, notes)
        return reply

    async def _run_tool(self, call: ToolCall) -> ToolEvent:
        allowed = self.spec.flow.tools_for(self.state)
        if call.name not in allowed:
            result = ToolResult(ok=False, error="not_allowed", data={
                "error": "not_allowed", "message": f"{call.name} is not allowed in the {self.state} state"})
            event = ToolEvent(call.name, dict(call.args), result, self.state)
            self.events.append(event)
            await self.recorder.tool_event(event, executed=False)
            return event
        self.ctx.state, self.ctx.now = self.state, self.clock()
        try:
            result = await self.tools.run(self.ctx, call)
        except Exception as exc:  # noqa: BLE001 - a crashed tool is a tool that is down, never a crashed call
            result = ToolResult(ok=False, error="unavailable", data={"error": "unavailable",
                                                                    "message": type(exc).__name__})
        event = ToolEvent(call.name, dict(call.args), result, self.state)
        self.events.append(event)
        self.history.append(Message("tool", call.name, event))
        await self.recorder.tool_event(event, executed=True)
        self._learn(event)
        return event

    def _learn(self, event: ToolEvent) -> None:
        """Code, not the model, remembers who the caller is: later tools get the contact id from here."""
        if event.result.ok and event.name in ("find_contact", "create_contact") and event.result.data.get("contact_id"):
            self.ctx.contact_id = uuid.UUID(str(event.result.data["contact_id"]))

    async def _after_tools(self, results: list[ToolEvent]) -> Reply | None:
        """Platform rules on tool results, before the brain sees them. A Reply here ends the turn."""
        for ev in results:
            if ev.name == "transfer_to_human":
                return await self._transfer_result(ev)
            if ev.result.error == "unavailable":
                reply = await self._handover(f"{ev.name} unavailable", [])
                return Reply(f"Sorry, I can't reach our system right now. {reply.text}", self.state,
                             reply.tool_results, reply.ended, reply.outcome)
        return None

    async def _handover(self, reason: str, events: list[ToolEvent]) -> Reply:
        """Give the call to a person; if nobody can take it, take a message."""
        if "transfer_to_human" in self.spec.flow.any_tools or "transfer_to_human" in self.spec.flow.tools_for(
                self.state):
            await self._move("transfer")
            ev = await self._run_tool(ToolCall("transfer_to_human", {"reason": reason}))
            reply = await self._transfer_result(ev)
            reply.tool_results = [ev]
            return reply
        await self._move("transfer")
        self.taking_message = True
        return Reply(NO_ONE, self.state)

    async def _transfer_result(self, ev: ToolEvent) -> Reply:
        await self._move("transfer")
        if ev.result.ok and ev.result.data.get("transferred", True) is not False:
            return Reply(TRANSFERRED, self.state, [ev], ended=True, outcome="transferred")
        self.taking_message = True
        return Reply(NO_ONE, self.state, [ev])

    async def _take_message(self, text: str) -> Reply:
        self.taking_message = False
        events = []
        t = time.perf_counter()
        if "take_message" in self.spec.flow.tools_for(self.state) or "take_message" in self.spec.flow.any_tools:
            events.append(await self._run_tool(ToolCall("take_message", {"message": text})))
        else:  # the flow has no take_message tool: the transcript itself is the message
            events.append(ToolEvent("take_message", {"message": text},
                                    ToolResult(ok=True, data={"logged": "transcript"}), self.state))
        outcome = "message_taken" if "message_taken" in self.spec.outcomes else self._best_outcome()
        return await self._finish_turn(MESSAGE_TAKEN, events, 0, _ms(t), True, outcome)

    async def _finish_turn(self, text: str, events: list[ToolEvent], llm_ms: int, tool_ms: int, understood: bool,
                           outcome: str | None, notes: list[str] | None = None) -> Reply:
        idx = None
        if text:
            self.history.append(Message("agent", text))
            idx = await self.recorder.turn("agent", text, self.state, llm_ms=llm_ms, tool_ms=tool_ms)
            self._last_agent_idx = idx
        if outcome:
            await self._end(outcome)
        return Reply(text, self.state, events, ended=self.ended, outcome=self.outcome, turn_idx=idx, llm_ms=llm_ms,
                     tool_ms=tool_ms, understood=understood, guard_notes=notes or [])

    async def _end(self, outcome: str) -> None:
        if self.ended:
            return
        if "end_call" in self.spec.flow.tools_for(self.state) and outcome != "transferred":
            await self._run_tool(ToolCall("end_call", {"outcome": outcome}))
        self.ended, self.outcome = True, outcome
        await self.recorder.ended(outcome, self.summary())

    async def _move(self, state: str | None) -> None:
        if not state or state == self.state:
            return
        if state not in self._state_names and state not in SPECIAL_STATES:
            return  # a state this agent does not have: ignored, the call stays where it is
        self.state = state
        await self.recorder.state_changed(state)

    # ------------------------------------------------------------ reading the call
    def _view(self, user_text: str | None, results: list[ToolEvent], step: int, starting: bool = False) -> BrainView:
        return BrainView(
            spec=self.spec, state=self.state, allowed=self.spec.flow.tools_for(self.state), state_for=self.state_for,
            user_text=user_text, results=results, history=self.history, scratch=self.scratch, now=self.clock(),
            tz=self.tz, services=self.services, direction=self.direction, purpose=self.purpose,
            contact_id=self.ctx.contact_id, caller_number=self.ctx.caller_number,
            tool_schemas=self.tools.schemas, step=step, starting=starting)

    def state_for(self, tool: str) -> str | None:
        """The state to be in to use `tool`: the current one if it allows it, else the first in the flow that does."""
        if tool in self.spec.flow.tools_for(self.state):
            return self.state
        for s in self.spec.flow.states:
            if tool in s.tools:
                return s.name
        return None

    def _best_outcome(self) -> str:
        for name, outcome in (("book_slot", "booked"), ("reschedule_booking", "rescheduled"),
                              ("cancel_booking", "cancelled"), ("schedule_callback", "callback_scheduled"),
                              ("take_message", "message_taken")):
            if any(ev.name == name and ev.result.ok for ev in self.events) and outcome in self.spec.outcomes:
                return outcome
        if any(ev.name == "search_knowledge" and ev.result.ok for ev in self.events):
            return "info_given" if "info_given" in self.spec.outcomes else "no_action"
        return "no_action" if "no_action" in self.spec.outcomes else self.spec.outcomes[0]

    def summary(self) -> str:
        """One line for the calls list, built from what the tools DID (not from what anyone said)."""
        done = []
        for ev in self.events:
            if not ev.result.ok:
                continue
            data = ev.result.data
            booking = data
            if ev.name == "book_slot":
                done.append(f"Booked {_label(booking, self.tz)}")
            elif ev.name == "reschedule_booking":
                done.append(f"Moved booking to {_label(booking, self.tz)}")
            elif ev.name == "cancel_booking":
                done.append("Cancelled a booking")
            elif ev.name == "schedule_callback":
                done.append("Callback scheduled")
            elif ev.name == "transfer_to_human" and data.get("transferred", True) is not False:
                done.append("Transferred to a person")
            elif ev.name == "take_message":
                done.append("Message taken")
            elif ev.name == "send_confirmation":
                done.append("confirmation " + str(data.get("status", "sent")).replace("_", " "))
        outcome = (self.outcome or "").replace("_", " ")
        return "; ".join(done) if done else (outcome[:1].upper() + outcome[1:] if outcome else "")

    def transcript(self) -> list[dict[str, Any]]:
        return [{"speaker": m.role, "text": m.text, **({"tool": m.tool.name, "ok": m.tool.result.ok}
                                                         if m.tool else {})} for m in self.history]


def _label(booking: dict[str, Any], tz: ZoneInfo) -> str:
    starts = booking.get("starts_at")
    name = booking.get("service") or ""
    if not starts:
        return name or "a slot"
    dt = datetime.fromisoformat(str(starts).replace("Z", "+00:00")).astimezone(tz)
    return f"{name + ' ' if name else ''}{dt.strftime('%a %b')} {dt.day} {dt.strftime('%H:%M')}".strip()


def _ms(t: float) -> int:
    return int((time.perf_counter() - t) * 1000)
