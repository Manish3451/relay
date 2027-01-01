"""The audio session: endpointing on synthetic audio, a full spoken turn with latency stages, and barge-in."""

from __future__ import annotations

import asyncio
from typing import Any

import numpy as np

from app.voice.audio.endpoint import EnergyEndpointer, SileroEndpointer
from app.voice.session import CallSession, _Voice
from app.voice.speech.fake import FakeSTT, FakeTTS
from tests.voice.test_orchestrator import make

RATE = 16_000


def tone(ms: int, amp: float = 0.3) -> bytes:
    t = np.arange(int(RATE * ms / 1000)) / RATE
    return (np.sin(2 * np.pi * 220 * t) * amp * 32767).astype(np.int16).tobytes()


def silence(ms: int) -> bytes:
    return b"\x00\x00" * int(RATE * ms / 1000)


def test_energy_endpointer_finds_start_and_end_in_samples() -> None:
    ep = EnergyEndpointer(silence_ms=400, early_ms=200)
    kinds = [e.kind for e in ep.feed(silence(300) + tone(800) + silence(600))]
    assert kinds == ["speech_start", "speech_confirmed", "maybe_end", "speech_end"]


def test_silero_does_not_take_a_tone_for_a_voice() -> None:
    """The reason for a neural VAD: a hum, a fan or a beep is loud but is not speech."""
    ep = SileroEndpointer()
    assert ep.feed(silence(500) + tone(300) + silence(500)) == []


def test_heard_text_follows_playback_time() -> None:
    v = _Voice(started_at=100.0, audio_s=4.0, parts=[("First sentence here.", 0.0), ("Second one now.", 2.0)])
    assert v.heard(100.0) == ""
    assert v.heard(100.0 + 0.25 + 2.0) == "First sentence here."
    assert v.heard(100.0 + 0.25 + 3.0).startswith("First sentence here. Second")


class Sink:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []
        self.audio = 0

    async def json(self, e: dict[str, Any]) -> None:
        self.events.append(e)

    async def bytes(self, b: bytes) -> None:
        self.audio += len(b)

    def kinds(self) -> list[str]:
        return [e["type"] for e in self.events]


async def _settle(session: CallSession) -> None:
    for _ in range(200):
        if not session.responding:
            return
        await asyncio.sleep(0.005)


async def test_spoken_turn_records_every_latency_stage() -> None:
    conv, stt, sink = make(), FakeSTT(), Sink()
    session = CallSession(conv, stt, FakeTTS(), sink.json, sink.bytes, endpointer=EnergyEndpointer(silence_ms=400),
                          smart_turn=False, wait_playback=False, instant_ack=True)
    await session.start()
    await _settle(session)
    stt.hear("Thursday afternoon please")
    await session.on_audio(silence(300) + tone(900) + silence(700))
    await _settle(session)
    latency = [e for e in sink.events if e["type"] == "latency"]
    assert len(latency) == 1
    lat = latency[0]
    assert lat["vad_ms"] >= 400 and lat["stt_ms"] >= 0 and lat["tts_ms"] is not None
    assert lat["first_audio_ms"] >= lat["vad_ms"]
    turn = conv.recorder.turns[lat["idx"]]
    assert turn.speaker == "agent" and turn.latency["first_audio_ms"] == lat["first_audio_ms"]
    assert {"vad", "turn", "tool", "state", "agent_text"} <= set(sink.kinds())
    assert sink.audio > 0


async def test_typed_turn_skips_hearing() -> None:
    conv, sink = make(), Sink()
    session = CallSession(conv, FakeSTT(), FakeTTS(), sink.json, sink.bytes, endpointer=EnergyEndpointer(),
                          wait_playback=False)
    await session.start()
    await session.on_text("sorry, wrong number")
    await _settle(session)
    assert sink.events[-1]["type"] == "ended" and sink.events[-1]["outcome"] == "wrong_number"
    assert session.closed.is_set()


async def test_barge_in_stops_the_voice_and_cuts_history() -> None:
    conv, stt, sink = make(), FakeSTT(), Sink()
    cleared = []

    async def clear() -> None:
        cleared.append(True)

    session = CallSession(conv, stt, FakeTTS(), sink.json, sink.bytes, endpointer=EnergyEndpointer(silence_ms=400),
                          clear=clear, smart_turn=False, wait_playback=True, instant_ack=False)
    await session.start()  # the long disclosure + greeting is "playing" (wait_playback)
    await asyncio.sleep(0.4)
    await session.on_audio(silence(300) + tone(700))  # 500 ms of real speech = confirmed → barge-in
    assert "barge_in" in sink.kinds() and cleared == [True]
    heard = next(e for e in sink.events if e["type"] == "barge_in")["heard_text"]
    agent = [m for m in conv.history if m.role == "agent"][-1].text
    assert agent == heard and len(heard) < len(conv.spec.disclosure())
    assert conv.recorder.turns[0].interrupted
    await session.close()


class SlowAckTTS(FakeTTS):
    """Fake voice where the short filler words ("Okay.") take 2 s to make, like a busy GPU did on 2027-01-01."""

    name = "slow-ack"

    async def synthesize(self, text, language="en", voice=None):  # type: ignore[no-untyped-def]
        if text in ("Okay.", "Right.", "Mm-hm."):
            await asyncio.sleep(2.0)
        async for chunk in super().synthesize(text, language, voice):
            yield chunk


async def test_a_slow_ack_never_holds_back_the_reply() -> None:
    from app.voice import session as session_module

    session_module.AUDIO_CACHE.clear()
    conv, stt, sink = make(), FakeSTT(), Sink()
    session = CallSession(conv, stt, SlowAckTTS(), sink.json, sink.bytes, endpointer=EnergyEndpointer(silence_ms=400),
                          smart_turn=False, wait_playback=False, instant_ack=True)
    await session.start()
    await _settle(session)
    stt.hear("Thursday afternoon please")
    await session.on_audio(silence(300) + tone(900) + silence(700))
    await _settle(session)
    lat = [e for e in sink.events if e["type"] == "latency"][0]
    assert lat["first_audio_ms"] - lat["vad_ms"] < 1000  # the ack wasn't ready, so it was skipped, not waited for
    await session.close()
