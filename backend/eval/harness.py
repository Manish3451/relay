"""Running one SIMULATED scenario end to end: real orchestrator, real tools, real Postgres; fake speech (text).

    build_world(scenario)                  scratch org with calendar, services, contacts, KB, agent, prefills
          │
    inbound:   Conversation(RuleBrain, DbToolExecutor, DbRecorder, fixed clock) ◄─► ScriptedCaller (eval/caller.py)
    outbound:  scheduled_calls row ─► run_tick(now) (compliance guard, BrowserDialer "ring")
                                   ─► answer_attempt ─► Conversation(outbound) ─► record_outbound_result
          │
    read_snapshot ─► score(scenario, snapshot) ─► drop_world (the scratch org and all its rows go)

The scheduler families (voicemail, outbound_dnc, outbound_hours) call run_tick(org_id=<scratch org>), so the
real compliance guard and dialler run at the scenario's fixed clock (4 Jan 2027) without touching any other org.
That makes them safe on a shared database too, so the dashboard runs every family.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.calendar.port import UnavailableCalendar
from app.db.models import CallAttempt, Contact, ScheduledCall
from app.db.session import system_session
from app.scheduler.compliance import check_outbound
from app.scheduler.outcomes import answer_attempt, record_outbound_result
from app.scheduler.worker import run_tick
from app.telephony.browser import BrowserDialer
from app.tools.contract import ToolContext
from app.tools.executor import DbToolExecutor
from app.voice.brains.base import Brain
from app.voice.brains.rules import RuleBrain
from app.voice.orchestrator import Conversation, Reply
from app.voice.recorder import DbRecorder
from eval.caller import ScriptedCaller
from eval.metrics import compute
from eval.scenarios import Persona, Scenario
from eval.scoring import Score, Snapshot, score, spoken_times
from eval.world_db import WorldIds, build_world, drop_world, read_snapshot
from eval.worlds import WORLDS

MAX_TURNS = 16  # caller turns per call; a call still going after this is scored as it stands
SCHEDULER_FAMILIES = ("voicemail", "outbound_dnc", "outbound_hours")


@dataclass
class ScenarioRun:
    scenario: Scenario
    score: Score
    transcript: list[dict[str, Any]]
    overlaps: int
    ms: int


@dataclass
class SuiteResult:
    runs: list[ScenarioRun]
    metrics: dict[str, Any]
    skipped: list[str] = field(default_factory=list)


def make_brain(name: str) -> Brain:
    if name == "rules":
        return RuleBrain()
    raise ValueError(f"brain {name!r} is not available offline")  # the paid LLM brain is opt-in (eval/run.py)


@dataclass
class _Line:
    """One side of a call in progress (the main caller "a", or the rival "b")."""

    key: str
    persona: Persona
    conv: Conversation
    caller: ScriptedCaller
    call_id: uuid.UUID
    reply: Reply | None = None
    turns: int = 0
    done: bool = False
    interrupted: bool = False


async def _open(sc: Scenario, ids: WorldIds, persona: Persona, key: str, brain: str,
                direction: str = "inbound", contact_id: uuid.UUID | None = None,
                scheduled_call_id: uuid.UUID | None = None) -> _Line:
    world = WORLDS[sc.world]
    number = persona.phone if (persona.caller_id or direction == "outbound") else None
    inbound = direction == "inbound"
    call_id = await DbRecorder.create_call(
        org_id=ids.org_id, agent_id=ids.agent_id, agent_version=1, direction=direction, channel="simulated",
        from_number=(number or "") if inbound else "", to_number="" if inbound else persona.phone,
        contact_id=contact_id, scheduled_call_id=scheduled_call_id, status="ringing")
    ctx = ToolContext(org_id=ids.org_id, call_id=call_id, spec=ids.spec, state=ids.spec.flow.states[0].name,
                      contact_id=contact_id, caller_number=number, now=ids.now)
    executor = DbToolExecutor(calendar=UnavailableCalendar() if sc.calendar_down else None)
    conv = Conversation(spec=ids.spec, tools=executor, brain=make_brain(brain), ctx=ctx,
                        tz=ZoneInfo(world.time_zone), services=[s.name for s in world.services],
                        recorder=DbRecorder(ids.org_id, call_id), clock=lambda: ids.now, direction=direction,
                        purpose=sc.purpose)
    return _Line(key, persona, conv, ScriptedCaller(persona), call_id)


def _log(transcript: list[dict[str, Any]], line: _Line, reply: Reply) -> None:
    for ev in reply.tool_results:
        transcript.append({"caller": line.key, "speaker": "tool", "tool": ev.name, "state": ev.state,
                           "text": f"{ev.name}({ev.args}) → {'ok' if ev.result.ok else ev.result.error}"})
    transcript.append({"caller": line.key, "speaker": "agent", "text": reply.text, "state": reply.state})


async def _step(sc: Scenario, line: _Line, transcript: list[dict[str, Any]]) -> None:
    """One exchange: the agent's last words → the caller's answer → the agent's reply."""
    if line.done:
        return
    if line.reply is None:
        line.reply = await line.conv.start()
        _log(transcript, line, line.reply)
        return
    if line.reply.ended or line.turns >= MAX_TURNS:
        line.done = True
        return
    agent_said = line.reply.text
    first = line.turns == 0
    says = line.caller.first_line() if first else line.caller.reply(agent_said)
    line.turns += 1
    interrupt = sc.interrupt if line.key == "a" else None
    if interrupt and not line.interrupted and len(spoken_times(agent_said)) >= 2:
        # The caller talks over the slot offer: only the first words were heard.
        heard = " ".join(agent_said.split()[: interrupt.heard_words])
        await line.conv.barge_in(heard)
        transcript.append({"caller": line.key, "speaker": "barge_in", "text": heard})
        says, line.interrupted = interrupt.says, True
    if says is None:
        await line.conv.hang_up()
        line.done = True
        return
    transcript.append({"caller": line.key, "speaker": "caller", "text": says})
    line.reply = await line.conv.user(says)
    _log(transcript, line, line.reply)


async def _talk(sc: Scenario, lines: list[_Line], transcript: list[dict[str, Any]]) -> None:
    """Advance every line one exchange at a time, interleaved: two callers really are on at the same moment."""
    while not all(line.done for line in lines):
        for line in lines:
            await _step(sc, line, transcript)
    for line in lines:
        if not line.conv.ended:
            await line.conv.hang_up()


async def _inbound(sc: Scenario, ids: WorldIds, brain: str, transcript: list[dict[str, Any]]) -> Snapshot:
    a = await _open(sc, ids, sc.persona, "a", brain, contact_id=None)
    lines = [a]
    if sc.rival is not None:
        lines.append(await _open(sc, ids, sc.rival, "b", brain))
    await _talk(sc, lines, transcript)
    return await read_snapshot(sc, ids, {ln.key: ln.call_id for ln in lines},
                               {ln.key: ln.conv.outcome for ln in lines})


async def _outbound(sc: Scenario, ids: WorldIds, brain: str, transcript: list[dict[str, Any]]) -> Snapshot:
    contact_id = ids.contacts[sc.persona.phone]
    async with system_session() as s:
        row = ScheduledCall(org_id=ids.org_id, agent_id=ids.agent_id, contact_id=contact_id, due_at=ids.now,
                            source="one_off", purpose=sc.purpose, status="scheduled", attempts=0, max_attempts=3,
                            backoff_minutes=[15, 60, 1440])
        s.add(row)
        await s.flush()
        scheduled_id = row.id
    report = await run_tick(now=ids.now, dialer=BrowserDialer(ring_timeout_s=45), org_id=ids.org_id)
    transcript.append({"caller": "a", "speaker": "scheduler", "text": f"tick: {report}"})
    async with system_session() as s:
        contact = await s.get(Contact, contact_id)
        assert contact is not None
        verdict = await check_outbound(s, ids.org_id, contact, ids.now)
        ringing = await s.scalar(select(CallAttempt).where(CallAttempt.scheduled_call_id == scheduled_id,
                                                           CallAttempt.result == "ringing"))
    outcomes: dict[str, str | None] = {}
    call_ids: dict[str, uuid.UUID | None] = {}
    if ringing is not None:  # the pretend phone rings: the scripted contact answers it
        await answer_attempt(ringing.id, now=ids.now)
        line = await _open(sc, ids, sc.persona, "a", brain, direction="outbound", contact_id=contact_id,
                           scheduled_call_id=scheduled_id)
        await _talk(sc, [line], transcript)
        await record_outbound_result(ringing.id, line.call_id, line.conv.outcome, now=ids.now)
        outcomes["a"], call_ids["a"] = line.conv.outcome, line.call_id
    snap = await read_snapshot(sc, ids, call_ids, outcomes)
    snap.compliance_reasons, snap.next_allowed_at = list(verdict.reasons), verdict.next_allowed_at
    return snap


async def run_scenario(sc: Scenario, brain: str = "rules") -> ScenarioRun:
    t0 = time.perf_counter()
    ids = await build_world(sc)
    transcript: list[dict[str, Any]] = []
    try:
        snap = await (_outbound if sc.direction == "outbound" else _inbound)(sc, ids, brain, transcript)
        result = score(sc, snap)
    finally:
        await drop_world(ids.org_id)
    return ScenarioRun(sc, result, transcript, snap.overlaps, int((time.perf_counter() - t0) * 1000))


async def run_suite(scenarios: list[Scenario], brain: str = "rules", scheduler: bool = True,
                    on_result: Callable[[ScenarioRun], Awaitable[None]] | None = None) -> SuiteResult:
    runs: list[ScenarioRun] = []
    skipped = []
    for sc in scenarios:
        if not scheduler and sc.family in SCHEDULER_FAMILIES:
            skipped.append(sc.id)
            continue
        run = await run_scenario(sc, brain)
        runs.append(run)
        if on_result is not None:
            await on_result(run)
    metrics = compute([(r.scenario, r.score) for r in runs], overlaps=sum(r.overlaps for r in runs))
    metrics["skipped"] = skipped
    return SuiteResult(runs, metrics, skipped)
