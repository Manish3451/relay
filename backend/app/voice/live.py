"""The live monitor's pipe: calls publish what happens, the dashboard's SSE stream listens.

    CallRecorder ── publish(org, "line", {...}) ──► LiveHub ──► one asyncio.Queue per open dashboard tab of that org
                                                       └── keeps the last few lines per call (GET /v1/live)

In memory, in one process: the web app runs as ONE container on Modal (modal_app.py, max_containers=1), and every
call's WebSocket lives in that container too. If the app ever runs as several copies, this becomes Postgres
LISTEN/NOTIFY; the publish/subscribe shape stays the same.
"""

from __future__ import annotations

import asyncio
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Any

QUEUE_SIZE = 256  # a tab that stops reading loses old events, it never blocks a call
LINES_KEPT = 6


@dataclass
class LiveEvent:
    type: str  # call_started | line | state | tool | call_ended
    data: dict[str, Any]


@dataclass
class LiveHub:
    _subs: dict[uuid.UUID, set[asyncio.Queue[LiveEvent]]] = field(default_factory=dict)
    _lines: dict[uuid.UUID, deque[dict[str, Any]]] = field(default_factory=dict)

    def subscribe(self, org_id: uuid.UUID) -> asyncio.Queue[LiveEvent]:
        q: asyncio.Queue[LiveEvent] = asyncio.Queue(maxsize=QUEUE_SIZE)
        self._subs.setdefault(org_id, set()).add(q)
        return q

    def unsubscribe(self, org_id: uuid.UUID, q: asyncio.Queue[LiveEvent]) -> None:
        subs = self._subs.get(org_id)
        if subs:
            subs.discard(q)
            if not subs:
                del self._subs[org_id]

    def publish(self, org_id: uuid.UUID, type_: str, data: dict[str, Any]) -> None:
        if type_ == "line":
            self._lines.setdefault(uuid.UUID(str(data["call_id"])), deque(maxlen=LINES_KEPT)).append(
                {"speaker": data["speaker"], "text": data["text"], "at_ms": data["at_ms"]})
        if type_ == "call_ended":
            self._lines.pop(uuid.UUID(str(data["call_id"])), None)
        for q in list(self._subs.get(org_id, ())):
            if q.full():
                q.get_nowait()  # drop the oldest: a slow tab must never slow a call down
            q.put_nowait(LiveEvent(type_, data))

    def last_lines(self, call_id: uuid.UUID) -> list[dict[str, Any]]:
        return list(self._lines.get(call_id, ()))


hub = LiveHub()
