"""Twilio's three doors into Relay. All answer 503 unless TELEPHONY_PROVIDER=twilio (and keys are set), and every
HTTP request must carry a valid X-Twilio-Signature.

    POST /telephony/twilio/voice    a call connected (inbound: To = one of our numbers; outbound: ?attempt=<id>)
                                    → a calls row + TwiML that streams the audio to the WebSocket below
    WS   /telephony/twilio/stream   Media Streams: the same CallSession as a browser call, audio converted
    POST /telephony/twilio/status   outbound status callback: no-answer / busy / failed → the scheduler retries
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import uuid
from xml.sax.saxutils import quoteattr

from fastapi import APIRouter, Request, Response, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.api.ws import claim_call
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.models import CallAttempt, Contact, PhoneNumber, ScheduledCall
from app.db.session import system_session
from app.scheduler.outcomes import record_dial_result
from app.telephony.twilio import pcm24k_to_twilio, twilio_to_pcm16k, valid_signature
from app.voice import tokens
from app.voice.recorder import DbRecorder
from app.voice.session import CallSession
from app.voice.setup import CallSpec, build_conversation, finish_call, load_agent
from app.voice.speech.factory import build_stt, build_tts

log = logging.getLogger(__name__)
router = APIRouter(prefix="/telephony/twilio", tags=["telephony"])
STATUS = {"no-answer": "no_answer", "busy": "busy", "failed": "failed", "canceled": "failed",
          "in-progress": "answered", "answered": "answered"}


def _settings_on() -> Settings:
    s = get_settings()
    if s.telephony_provider != "twilio" or not (s.twilio_account_sid and s.twilio_auth_token):
        raise AppError("paid_provider_off", "Twilio is not switched on for this deployment.", status=503)
    return s


async def _checked_form(request: Request, s: Settings) -> dict[str, str]:
    form = {k: str(v) for k, v in (await request.form()).items()}
    url = s.public_base_url.rstrip("/") + request.url.path + (f"?{request.url.query}" if request.url.query else "")
    assert s.twilio_auth_token is not None
    if not valid_signature(s.twilio_auth_token.get_secret_value(), url, form,
                           request.headers.get("x-twilio-signature")):
        raise AppError("forbidden", "bad Twilio signature", status=403)
    return form


def _twiml(stream_url: str, ticket: str) -> Response:
    body = (f'<?xml version="1.0" encoding="UTF-8"?><Response><Connect><Stream url={quoteattr(stream_url)}>'
            f'<Parameter name="ticket" value={quoteattr(ticket)}/></Stream></Connect></Response>')
    return Response(body, media_type="application/xml")


def _reject(text: str) -> Response:
    return Response(f'<?xml version="1.0" encoding="UTF-8"?><Response><Say>{text}</Say><Hangup/></Response>',
                    media_type="application/xml")


@router.post("/voice")
async def voice(request: Request, attempt: uuid.UUID | None = None) -> Response:
    s = _settings_on()
    form = await _checked_form(request, s)
    call = await (_outbound(attempt, form) if attempt else _inbound(form))
    if call is None:
        return _reject("Sorry, this number is not in service.")
    ticket = tokens.sign(call.to_claims(), s, ttl_s=300)
    stream = s.public_base_url.rstrip("/").replace("https://", "wss://").replace("http://", "ws://")
    return _twiml(f"{stream}/telephony/twilio/stream", ticket)


async def _inbound(form: dict[str, str]) -> CallSpec | None:
    """The org comes from the number that was called, never from anything the caller sends."""
    async with system_session() as s:
        number = await s.scalar(select(PhoneNumber).where(PhoneNumber.e164 == form.get("To", ""),
                                                          PhoneNumber.status == "active"))
    if number is None or number.agent_id is None:
        return None
    _, version = await load_agent(number.org_id, number.agent_id, use_draft=False)
    call_id = await DbRecorder.create_call(org_id=number.org_id, agent_id=number.agent_id, agent_version=version,
                                           direction="inbound", channel="twilio", from_number=form.get("From", ""),
                                           to_number=number.e164, provider_sid=form.get("CallSid"))
    return CallSpec(org_id=number.org_id, call_id=call_id, agent_id=number.agent_id, agent_version=version,
                    channel="twilio", caller_number=form.get("From") or None)


async def _outbound(attempt_id: uuid.UUID, form: dict[str, str]) -> CallSpec | None:
    async with system_session() as s:
        attempt = await s.get(CallAttempt, attempt_id)
        sc = await s.get(ScheduledCall, attempt.scheduled_call_id) if attempt else None
        contact = await s.get(Contact, sc.contact_id) if sc else None
    if attempt is None or sc is None or contact is None:
        return None
    await record_dial_result(attempt_id, "answered")
    _, version = await load_agent(sc.org_id, sc.agent_id, use_draft=False)
    call_id = await DbRecorder.create_call(org_id=sc.org_id, agent_id=sc.agent_id, agent_version=version,
                                           direction="outbound", channel="twilio", to_number=contact.phone_e164,
                                           from_number=form.get("From", ""), contact_id=contact.id,
                                           scheduled_call_id=sc.id, provider_sid=form.get("CallSid"))
    return CallSpec(org_id=sc.org_id, call_id=call_id, agent_id=sc.agent_id, agent_version=version,
                    direction="outbound", channel="twilio", contact_id=contact.id,
                    caller_number=contact.phone_e164, purpose=sc.purpose, attempt_id=attempt_id)


@router.post("/status")
async def status(request: Request, attempt: uuid.UUID) -> Response:
    s = _settings_on()
    form = await _checked_form(request, s)
    result = STATUS.get(form.get("CallStatus", ""))
    if result:
        await record_dial_result(attempt, result, reason=f"twilio: {form.get('CallStatus')}")
    return Response(status_code=204)


@router.websocket("/stream")
async def stream(ws: WebSocket) -> None:
    s = get_settings()
    if s.telephony_provider != "twilio":
        await ws.close(code=4503)
        return
    await ws.accept()
    stream_sid, call, session = "", None, None
    lock = asyncio.Lock()

    async def send(event: dict) -> None:
        async with lock:
            await ws.send_text(json.dumps(event))

    async def send_json(event: dict) -> None:
        return None  # the phone has no screen: events are only for browser calls (the recorder keeps the trace)

    async def send_audio(chunk: bytes) -> None:
        await send({"event": "media", "streamSid": stream_sid, "media": {"payload": pcm24k_to_twilio(chunk)}})

    async def clear() -> None:
        await send({"event": "clear", "streamSid": stream_sid})  # drop the audio Twilio has queued (barge-in)

    try:
        while True:
            msg = json.loads(await ws.receive_text())
            kind = msg.get("event")
            if kind == "start":
                stream_sid = msg["start"]["streamSid"]
                try:
                    call = CallSpec.from_claims(tokens.verify(msg["start"]["customParameters"]["ticket"], s))
                except (tokens.BadToken, KeyError):
                    return
                if not await claim_call(call):
                    return
                conv = await build_conversation(call, s)
                session = CallSession(conv, build_stt(s, conv.spec.voice), build_tts(s, conv.spec.voice),
                                      send_json, send_audio, clear=clear)
                await session.start()
            elif kind == "media" and session is not None:
                await session.on_audio(twilio_to_pcm16k(msg["media"]["payload"]))
                if session.closed.is_set():
                    return
            elif kind == "stop":
                return
    except WebSocketDisconnect:
        pass
    finally:
        if session is not None and call is not None:
            await session.close()
            await finish_call(call, session.conv.outcome)
        with contextlib.suppress(RuntimeError, WebSocketDisconnect):
            await ws.close()
