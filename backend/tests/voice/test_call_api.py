"""A whole browser test call through the real app and database: ticket → WebSocket → typed turns → saved call.

The WebSocket is driven with a tiny in-process ASGI driver on the test's own event loop (the async DB pool
is bound to that loop, so a threaded TestClient would not do)."""

from __future__ import annotations

import asyncio
import functools
import json
import uuid
from typing import Any

import pytest
from sqlalchemy import select

from app.db.models import Call, ToolRun, Turn
from app.db.session import system_session
from app.voice import session as session_module
from app.voice.live import hub


class Socket:
    """Enough of an ASGI WebSocket client for a test: send text/bytes, read events, see the close code."""

    def __init__(self, app: Any, path: str):
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.outbox: asyncio.Queue = asyncio.Queue()
        scope = {"type": "websocket", "path": path, "raw_path": path.encode(), "query_string": b"", "headers": [],
                 "scheme": "ws", "server": ("test", 80), "client": ("test", 1), "subprotocols": [],
                 "root_path": "", "asgi": {"version": "3.0"}}
        self.inbox.put_nowait({"type": "websocket.connect"})
        self.task = asyncio.create_task(app(scope, self.inbox.get, self.outbox.put))
        self.close_code: int | None = None
        self.audio_bytes = 0

    async def first(self) -> dict:
        return await asyncio.wait_for(self.outbox.get(), 10)

    def send_json(self, event: dict) -> None:
        self.inbox.put_nowait({"type": "websocket.receive", "text": json.dumps(event)})

    async def events_until(self, kind: str, final: bool = False) -> list[dict]:
        """Every JSON event up to and including the first of `kind` (binary audio is only counted).
        final=True waits for the last agent_text of a reply (the one with "final": true)."""
        got: list[dict] = []
        while True:
            msg = await asyncio.wait_for(self.outbox.get(), 10)
            if msg["type"] == "websocket.close":
                self.close_code = msg.get("code")
                raise AssertionError(f"closed ({self.close_code}) before {kind}: {got}")
            if msg.get("bytes"):
                self.audio_bytes += len(msg["bytes"])
                continue
            if msg.get("text"):
                got.append(json.loads(msg["text"]))
                if got[-1]["type"] == kind and (not final or got[-1].get("final")):
                    return got

    async def done(self) -> None:
        self.inbox.put_nowait({"type": "websocket.disconnect", "code": 1000})
        await asyncio.wait_for(self.task, 10)


@pytest.fixture
def app(client, monkeypatch: pytest.MonkeyPatch):
    # The fake voice is silence; skip waiting for it to "play" so the test takes milliseconds, not seconds.
    import app.api.ws as ws_module
    monkeypatch.setattr(ws_module, "CallSession", functools.partial(session_module.CallSession,
                                                                    wait_playback=False))
    return client._transport.app


async def _agent(client, headers) -> str:
    r = await client.post("/v1/agents", headers=headers, json={"name": "Front desk", "template": "booking"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def test_browser_test_call_end_to_end(client, org_headers, app) -> None:
    agent_id = await _agent(client, org_headers)
    r = await client.post(f"/v1/agents/{agent_id}/test-call", headers=org_headers, json={"use_draft": True})
    assert r.status_code == 200, r.text
    ticket = r.json()
    assert ticket["ws_url"].startswith("/ws/call/") and ticket["expires_in"] == 120

    queue = hub.subscribe(uuid.UUID(org_headers["X-Org-Id"]))
    sock = Socket(app, ticket["ws_url"])
    assert (await sock.first())["type"] == "websocket.accept"
    ready = await sock.events_until("ready")
    assert ready[-1]["sample_rate_in"] == 16000 and ready[-1]["sample_rate_out"] == 24000
    opening = await sock.events_until("agent_text", final=True)
    assert "automated assistant" in opening[-1]["text"]
    assert sock.audio_bytes > 0  # the agent's voice came as binary PCM

    r = await client.get("/v1/live", headers=org_headers)
    assert r.status_code == 200 and [c["id"] for c in r.json()["items"]] == [ticket["call_id"]]

    sock.send_json({"type": "text", "text": "Do you have parking at the office?"})
    turn = await sock.events_until("latency")
    assert any(e["type"] == "turn" and e["speaker"] == "caller" for e in turn)
    assert any(e["type"] == "tool" and e["tool"] == "search_knowledge" for e in turn)
    latency = turn[-1]
    assert {"vad_ms", "stt_ms", "llm_ms", "tool_ms", "tts_ms", "first_audio_ms"} <= set(latency)

    sock.send_json({"type": "text", "text": "Sorry, wrong number."})
    end = await sock.events_until("ended")
    assert end[-1]["outcome"] == "wrong_number"
    await sock.done()

    async with system_session() as s:
        call = await s.get(Call, uuid.UUID(ticket["call_id"]))
        turns = (await s.execute(select(Turn).where(Turn.call_id == call.id).order_by(Turn.idx))).scalars().all()
        runs = (await s.execute(select(ToolRun).where(ToolRun.call_id == call.id))).scalars().all()
    assert call.status == "ended" and call.outcome == "wrong_number" and call.is_test and call.channel == "browser"
    assert call.ended_at is not None and call.duration_ms is not None
    assert [t.speaker for t in turns] == ["agent", "caller", "agent", "caller", "agent"]
    assert turns[1].text == "Do you have parking at the office?"
    assert turns[2].first_audio_ms is not None  # latency is kept per agent turn
    assert any(r.tool == "search_knowledge" for r in runs)

    assert not queue.empty()  # the live monitor was told
    hub.unsubscribe(uuid.UUID(org_headers["X-Org-Id"]), queue)

    replay = Socket(app, ticket["ws_url"])  # the ticket is good for one connection only
    assert (await replay.first()) == {"type": "websocket.close", "code": 4409,
                                      "reason": "this call already started or ended"}


async def test_bad_ticket_is_refused(app) -> None:
    sock = Socket(app, "/ws/call/forged.ticket")
    msg = await sock.first()
    assert msg["type"] == "websocket.close" and msg["code"] == 4401


async def test_test_call_needs_an_agent_of_this_org(client, org_headers) -> None:
    r = await client.post(f"/v1/agents/{uuid.uuid4()}/test-call", headers=org_headers)
    assert r.status_code == 404


async def test_nothing_ringing(client, org_headers) -> None:
    r = await client.get("/v1/calls/ringing", headers=org_headers)
    assert r.status_code == 200 and r.json() == {"items": []}
    r = await client.post(f"/v1/calls/ringing/{uuid.uuid4()}/answer", headers=org_headers)
    assert r.status_code == 404


async def test_speech_status_fake_is_always_ready(client, org_headers) -> None:
    r = await client.get("/v1/speech/status", headers=org_headers)
    assert r.status_code == 200
    assert r.json() == {"provider": "fake", "ready": True, "sleeps": False, "detail": None}


async def test_speech_status_reports_a_sleeping_gpu_as_not_ready(client, org_headers, monkeypatch) -> None:
    from app.api.v1 import voice
    from app.core.config import get_settings

    down = get_settings().model_copy(update={"stt_provider": "speech", "tts_provider": "speech",
                                             "speech_url": "http://127.0.0.1:9"})  # nothing listens on port 9
    monkeypatch.setattr(voice, "get_settings", lambda: down)
    body = (await client.get("/v1/speech/status", headers=org_headers)).json()
    assert body["provider"] == "speech" and body["ready"] is False and body["detail"]


async def test_speech_status_needs_login(client) -> None:
    assert (await client.get("/v1/speech/status")).status_code in (401, 403)  # refused without an org
