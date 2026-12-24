"""The call recorder: everything a call does is written down, so the call detail page can show it later.

    Conversation / session ──► Recorder ──► calls row (status, state, outcome, summary, duration)
                                        ├─► turns rows (text, state, latency stages, interrupted + heard_text)
                                        ├─► tool_runs rows, only for calls the orchestrator REFUSED (the tool layer
                                        │   writes every call it runs itself)
                                        └─► the live hub (live.py): the Live calls page sees each line at once

Two recorders share one shape: DbRecorder (real calls: Postgres) and MemoryRecorder (tests and evals that only
need the transcript). The org of a call comes from its agent or number, NEVER from the caller.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from sqlalchemy import update

from app.db.models import Call, ToolRun, Turn
from app.db.session import system_session
from app.voice.brains.base import ToolEvent
from app.voice.live import LiveHub, hub

LATENCY_FIELDS = ("vad_ms", "stt_ms", "llm_ms", "tool_ms", "tts_ms", "first_audio_ms")


class Recorder(Protocol):
    call_id: uuid.UUID | None

    async def begin(self) -> None: ...

    async def turn(self, speaker: str, text: str, state: str, **latency: int | None) -> int:
        """Write one line; returns its idx (0, 1, 2, ...)."""
        ...

    async def latency(self, idx: int, **latency: int | None) -> None: ...

    async def interrupted(self, idx: int, heard_text: str) -> None: ...

    async def state_changed(self, state: str) -> None: ...

    async def tool_event(self, event: ToolEvent, executed: bool) -> None: ...

    async def ended(self, outcome: str, summary: str) -> None: ...


@dataclass
class RecordedTurn:
    idx: int
    speaker: str
    text: str
    state: str
    at_ms: int
    latency: dict[str, int | None] = field(default_factory=dict)
    interrupted: bool = False
    heard_text: str | None = None


@dataclass
class MemoryRecorder:
    """Keeps everything in lists. For unit tests and the eval harness."""

    call_id: uuid.UUID | None = None
    turns: list[RecordedTurn] = field(default_factory=list)
    tools: list[ToolEvent] = field(default_factory=list)
    states: list[str] = field(default_factory=list)
    outcome: str | None = None
    summary: str = ""
    _t0: float = field(default_factory=time.perf_counter)

    async def begin(self) -> None:
        return None

    async def turn(self, speaker: str, text: str, state: str, **latency: int | None) -> int:
        idx = len(self.turns)
        self.turns.append(RecordedTurn(idx, speaker, text, state, _ms_since(self._t0), dict(latency)))
        return idx

    async def latency(self, idx: int, **latency: int | None) -> None:
        self.turns[idx].latency.update({k: v for k, v in latency.items() if v is not None})

    async def interrupted(self, idx: int, heard_text: str) -> None:
        self.turns[idx].interrupted, self.turns[idx].heard_text = True, heard_text

    async def state_changed(self, state: str) -> None:
        self.states.append(state)

    async def tool_event(self, event: ToolEvent, executed: bool) -> None:
        self.tools.append(event)

    async def ended(self, outcome: str, summary: str) -> None:
        self.outcome, self.summary = outcome, summary


class DbRecorder:
    """Writes the call to Postgres (short transactions, one per event) and publishes it to the live hub."""

    def __init__(self, org_id: uuid.UUID, call_id: uuid.UUID, live: LiveHub = hub):
        self.org_id, self.call_id, self.live = org_id, call_id, live
        self._t0 = time.perf_counter()
        self._started = datetime.now(UTC)
        self._next_idx = 0

    @staticmethod
    async def create_call(*, org_id: uuid.UUID, agent_id: uuid.UUID | None, agent_version: int | None,
                          direction: str, channel: str, from_number: str = "", to_number: str = "",
                          contact_id: uuid.UUID | None = None, scheduled_call_id: uuid.UUID | None = None,
                          is_test: bool = False, status: str = "ringing", provider_sid: str | None = None) -> uuid.UUID:
        """The calls row, before any audio flows (a test call is 'ringing' until its WebSocket connects)."""
        async with system_session() as s:
            call = Call(org_id=org_id, agent_id=agent_id, agent_version=agent_version, direction=direction,
                        channel=channel, from_number=from_number, to_number=to_number, contact_id=contact_id,
                        scheduled_call_id=scheduled_call_id, is_test=is_test, status=status, state="greet",
                        provider_sid=provider_sid)
            s.add(call)
            await s.flush()
            return call.id

    async def begin(self) -> None:
        self._t0, self._started = time.perf_counter(), datetime.now(UTC)
        async with system_session() as s:
            await s.execute(update(Call).where(Call.id == self.call_id).values(status="live", started_at=self._started))
            call = await s.get(Call, self.call_id)
            assert call is not None
            snapshot = {"id": str(call.id), "number": call.number, "agent_id": str(call.agent_id) if call.agent_id
                        else None, "direction": call.direction, "channel": call.channel, "status": "live",
                        "state": call.state, "from_number": call.from_number, "to_number": call.to_number,
                        "is_test": call.is_test, "started_at": self._started.isoformat()}
        self.live.publish(self.org_id, "call_started", snapshot)

    async def turn(self, speaker: str, text: str, state: str, **latency: int | None) -> int:
        idx, at_ms = self._next_idx, _ms_since(self._t0)
        self._next_idx += 1
        async with system_session() as s:
            s.add(Turn(org_id=self.org_id, call_id=self.call_id, idx=idx, speaker=speaker, text=text, state=state,
                       at_ms=at_ms, **{k: v for k, v in latency.items() if k in LATENCY_FIELDS}))
        self.live.publish(self.org_id, "line", {"call_id": str(self.call_id), "idx": idx, "speaker": speaker,
                                                "text": text, "state": state, "at_ms": at_ms})
        return idx

    async def latency(self, idx: int, **latency: int | None) -> None:
        values = {k: v for k, v in latency.items() if k in LATENCY_FIELDS and v is not None}
        if not values:
            return
        async with system_session() as s:
            await s.execute(update(Turn).where(Turn.call_id == self.call_id, Turn.idx == idx).values(**values))

    async def interrupted(self, idx: int, heard_text: str) -> None:
        async with system_session() as s:
            await s.execute(update(Turn).where(Turn.call_id == self.call_id, Turn.idx == idx)
                            .values(interrupted=True, heard_text=heard_text))

    async def state_changed(self, state: str) -> None:
        async with system_session() as s:
            await s.execute(update(Call).where(Call.id == self.call_id).values(state=state))
        self.live.publish(self.org_id, "state", {"call_id": str(self.call_id), "state": state})

    async def tool_event(self, event: ToolEvent, executed: bool) -> None:
        if not executed:  # refused before it ran: the tool layer never saw it, so the log is written here
            async with system_session() as s:
                s.add(ToolRun(org_id=self.org_id, call_id=self.call_id, tool=event.name, state=event.state,
                              input=event.args, output=event.result.data, ok=False, error=event.result.error,
                              ms=0))
        self.live.publish(self.org_id, "tool", {"call_id": str(self.call_id), "tool": event.name,
                                                "ok": event.result.ok})

    async def ended(self, outcome: str, summary: str) -> None:
        now = datetime.now(UTC)
        async with system_session() as s:
            await s.execute(update(Call).where(Call.id == self.call_id).values(
                status="ended", outcome=outcome, summary=summary, ended_at=now,
                duration_ms=int((now - self._started).total_seconds() * 1000)))
        self.live.publish(self.org_id, "call_ended", {"call_id": str(self.call_id), "outcome": outcome})


def _ms_since(t0: float) -> int:
    return int((time.perf_counter() - t0) * 1000)


def latency_dict(**values: Any) -> dict[str, int | None]:
    return {k: (int(v) if v is not None else None) for k, v in values.items() if k in LATENCY_FIELDS}
