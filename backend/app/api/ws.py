"""WS /ws/call/{ticket}: a browser call. The ticket comes from POST /v1/agents/{id}/test-call or from answering
the pretend phone (app/api/v1/voice.py); it is signed, short-lived, and good for one connection.

    browser → server   binary: 16-bit mono PCM, 16 kHz (20 ms frames)
                       text:   {"type": "text", "text": "..."}   a typed turn
                               {"type": "hangup"}
    server → browser   binary: 16-bit mono PCM, 24 kHz (the agent's voice)
                       text:   ready, vad, turn, agent_text, tool, state, barge_in, latency, ended, error
                               (shapes in docs/CONTRACTS.md)
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import update

from app.core.config import get_settings
from app.db.models import Call
from app.db.session import system_session
from app.voice import tokens
from app.voice.session import CallSession
from app.voice.setup import CallSpec, build_conversation, finish_call
from app.voice.speech.factory import build_stt, build_tts
from app.voice.speech.ports import IN_RATE, OUT_RATE

log = logging.getLogger(__name__)
router = APIRouter()


async def claim_call(call: CallSpec) -> bool:
    """One connection per ticket: only a call still 'ringing' may go live (a replayed ticket is refused)."""
    async with system_session() as s:
        result = await s.execute(update(Call).where(Call.id == call.call_id, Call.org_id == call.org_id,
                                                    Call.status == "ringing").values(status="live"))
        return bool(result.rowcount)


@router.websocket("/ws/call/{ticket}")
async def call_socket(ws: WebSocket, ticket: str) -> None:
    settings = get_settings()
    try:
        call = CallSpec.from_claims(tokens.verify(ticket, settings))
    except tokens.BadToken:
        await ws.close(code=4401, reason="bad or expired ticket")
        return
    if not await claim_call(call):
        await ws.close(code=4409, reason="this call already started or ended")
        return
    await ws.accept()
    conv = await build_conversation(call, settings)
    stt, tts = build_stt(settings, conv.spec.voice), build_tts(settings, conv.spec.voice)
    lock = asyncio.Lock()  # one writer at a time on the socket

    async def send_json(event: dict) -> None:
        async with lock:
            await ws.send_text(json.dumps(event, default=str))

    async def send_audio(chunk: bytes) -> None:
        async with lock:
            await ws.send_bytes(chunk)

    session = CallSession(conv, stt, tts, send_json, send_audio)
    try:
        await send_json({"type": "ready", "call_id": str(call.call_id), "sample_rate_in": IN_RATE,
                         "sample_rate_out": OUT_RATE})
        await session.start()
        await _pump(ws, session)
    except WebSocketDisconnect:
        pass
    finally:
        await session.close()
        await stt.aclose()
        await tts.aclose()
        await finish_call(call, conv.outcome)
        with contextlib.suppress(RuntimeError, WebSocketDisconnect):
            await ws.close()


async def _pump(ws: WebSocket, session: CallSession) -> None:
    """Feed the socket into the session until hang-up, disconnect, or the agent ends the call."""
    ended = asyncio.create_task(session.closed.wait())
    try:
        while True:
            receive = asyncio.create_task(ws.receive())
            done, _ = await asyncio.wait({receive, ended}, return_when=asyncio.FIRST_COMPLETED)
            if ended in done:
                receive.cancel()
                return
            msg = receive.result()
            if msg["type"] == "websocket.disconnect":
                return
            if msg.get("bytes"):
                await session.on_audio(msg["bytes"])
            elif msg.get("text"):
                try:
                    event = json.loads(msg["text"])
                except json.JSONDecodeError:
                    continue
                if event.get("type") == "hangup":
                    return
                if event.get("type") == "text":
                    await session.on_text(str(event.get("text", "")))
    finally:
        ended.cancel()
