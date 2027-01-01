"""One live call with audio: listening all the time, speaking when the agent talks. Adapted from Earshot's
duplex/session.py; the dialogue itself is the Conversation (orchestrator.py), so this file is only about sound.

    LISTENING (on_audio, every frame)                       RESPONDING (one asyncio Task per reply)
    pcm ─► endpointer (Silero VAD) ─► speech_end ─┐          STT ─► Conversation.user() ─► sentences ─► TTS ─► audio out
              │ maybe_end (200 ms quiet): early STT starts   └──────── started here
              │ smart turn: "Thursday and…" → wait longer
              └ speech_confirmed while the agent talks = BARGE-IN: stop sending, tell the browser to drop its queue,
                keep in the history only the words the caller heard

Latency of every agent turn is measured in stages and saved on the turn (recorder.latency):
    vad_ms (silence that ended the turn) + stt_ms + llm_ms + tool_ms + tts_ms ≈ first_audio_ms (caller stops → sound)
Audio time is counted in samples (endpointer), the reply's stages with the monotonic clock.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections import OrderedDict
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.voice.audio.endpoint import Endpointer, make_endpointer
from app.voice.orchestrator import Conversation, Reply
from app.voice.sentences import SentenceSplitter
from app.voice.speakable import speakable
from app.voice.speech.ports import OUT_RATE, STT, TTS, SpeechError
from app.voice.turn import WAIT_MS, wait_for

log = logging.getLogger(__name__)
SendJson = Callable[[dict[str, Any]], Awaitable[None]]
SendAudio = Callable[[bytes], Awaitable[None]]
Clear = Callable[[], Awaitable[None]]

PLAYBACK_MARGIN_S = 0.25  # the browser's own buffering before sound comes out
JUDGE_LIMIT_MS = 700  # smart turn: if the early transcript is not back by this much silence, stop waiting for it
ACKS = {"en": ["Okay.", "Right.", "Mm-hm."], "hi": ["अच्छा।", "हम्म।", "जी।"]}
AUDIO_CACHE: OrderedDict[tuple[str, str, str, str], list[bytes]] = OrderedDict()
AUDIO_CACHE_SIZE, CACHE_MAX_CHARS = 64, 60


@dataclass
class _Voice:
    """What one reply has spoken: when sound started, how much was sent, where each sentence starts (seconds)."""

    started_at: float | None = None
    audio_s: float = 0.0
    parts: list[tuple[str, float]] = field(default_factory=list)

    def heard(self, now: float) -> str:
        """The words that had come out of the caller's speaker by `now` (whole sentences, then part of one)."""
        if self.started_at is None:
            return ""
        played = now - self.started_at - PLAYBACK_MARGIN_S
        out = []
        for i, (text, at) in enumerate(self.parts):
            if at >= played:
                break
            end = self.parts[i + 1][1] if i + 1 < len(self.parts) else self.audio_s
            if end <= played:
                out.append(text)
            else:
                words = text.split()
                out.append(" ".join(words[: int(len(words) * (played - at) / max(end - at, 1e-6))]))
        return " ".join(w for w in out if w)


def _ms(t: float) -> int:
    return int((time.perf_counter() - t) * 1000)


class CallSession:
    def __init__(self, conv: Conversation, stt: STT, tts: TTS, send_json: SendJson, send_audio: SendAudio, *,
                 endpointer: Endpointer | None = None, clear: Clear | None = None, instant_ack: bool = True,
                 smart_turn: bool = True, wait_playback: bool = True):
        self.conv, self.stt, self.tts = conv, stt, tts
        self.send_json, self.send_audio, self.clear = send_json, send_audio, clear
        voice = conv.spec.voice
        self.language, self.speaker = voice.language, voice.voice
        self.endpointer = endpointer or make_endpointer("silero")
        if voice.endpointing == "fixed":
            self.endpointer.silence_ms, smart_turn = voice.fixed_silence_ms, False
        self.smart_turn, self.wait_playback = smart_turn, wait_playback
        self.acks = ACKS.get(self.language, ACKS["en"]) if instant_ack else []
        self.acks_said = 0
        self.reply: asyncio.Task[None] | None = None
        self.thinking: asyncio.Task[Reply] | None = None
        self.early: tuple[int, asyncio.Task[str]] | None = None
        self.judging: asyncio.Task[None] | None = None
        self.warming: asyncio.Task[None] | None = None
        self.voice: _Voice | None = None
        self.closed = asyncio.Event()

    @property
    def responding(self) -> bool:
        return self.reply is not None and not self.reply.done()

    # ------------------------------------------------------------ the call starts / ends
    async def start(self) -> None:
        """The agent speaks first: the disclosure line and the opening."""
        reply = await self.conv.start()
        await self._events(reply)
        self.reply = asyncio.create_task(self._say(reply, timings={}, heard_at=None))
        if self.acks:
            self.warming = asyncio.create_task(self._warm_acks(self.reply))

    async def _warm_acks(self, greeting: asyncio.Task[None]) -> None:
        """Make the "Okay." / "Right." audio while the greeting plays, so an ack never waits for the speech service.
        (Measured 2027-01-01 on the GPU: an ack made on demand held the real reply back by about 3.8 s.)"""
        with contextlib.suppress(Exception):
            await asyncio.shield(greeting)  # the greeting goes first on the speech service
        for text in self.acks:
            with contextlib.suppress(SpeechError):
                async for _ in self._audio(text):
                    pass

    async def close(self) -> None:
        for task in (self.judging, self.warming, self.early[1] if self.early else None, self.reply):
            if task is not None and not task.done():
                task.cancel()
        if self.thinking is not None and not self.thinking.done():
            with contextlib.suppress(Exception):
                await self.thinking
        await self.conv.hang_up()
        self.closed.set()

    # ------------------------------------------------------------ LISTENING
    async def on_audio(self, pcm: bytes) -> None:
        if self.conv.ended:
            return
        if len(pcm) % 2:
            pcm = pcm[:-1]
        for ev in self.endpointer.feed(pcm):
            if ev.kind == "speech_start":
                await self.send_json({"type": "vad", "speaking": True})
            elif ev.kind == "speech_confirmed":
                if self.responding:
                    await self._barge_in()
            elif ev.kind == "maybe_end":
                if not self.responding:
                    self._drop_early()
                    self.early = (ev.pause, asyncio.create_task(self._transcribe(ev.audio)))
                    if self.smart_turn:
                        self.endpointer.hold(JUDGE_LIMIT_MS)
                        self.judging = asyncio.create_task(self._judge(ev.pause, self.early[1]))
            else:  # speech_end
                await self._turn_ended(ev.audio, ev.pause, ev.quiet_ms)

    async def on_text(self, text: str) -> None:
        """A typed turn (tests, accessibility, the dashboard's text box): no hearing stage."""
        if self.conv.ended or not text.strip():
            return
        if self.responding:
            await self._barge_in()
        await self._wait_thinking()
        self.reply = asyncio.create_task(self._respond(None, text.strip(), time.perf_counter(), 0, None))

    async def _judge(self, pause: int, early: asyncio.Task[str]) -> None:
        """Smart turn: once the early words are in, wait longer if they sound unfinished; else end on time."""
        try:
            text = await early
        except Exception:  # noqa: BLE001 - no early words: just end the turn on the usual silence
            text = ""
        if self.endpointer.pause != pause or self.responding:
            return
        verdict = wait_for(text) if text else "finished"
        if verdict != "finished":
            self.endpointer.hold(WAIT_MS[verdict])
            return
        ev = self.endpointer.release()
        if ev is not None:
            await self._turn_ended(ev.audio, ev.pause, ev.quiet_ms)

    async def _turn_ended(self, audio: bytes, pause: int, quiet_ms: float) -> None:
        await self.send_json({"type": "vad", "speaking": False})
        if not audio or self.responding or self.conv.ended:
            self._drop_early()
            return
        early = None
        if self.early and self.early[0] == pause:
            early, self.early = self.early[1], None
        self._drop_early()
        await self._wait_thinking()
        self.reply = asyncio.create_task(self._respond(audio, None, time.perf_counter(), int(quiet_ms), early))

    async def _transcribe(self, audio: bytes) -> str:
        return (await self.stt.transcribe(audio, self.language)).text.strip()

    def _drop_early(self) -> None:
        if self.early:
            self.early[1].cancel()
            self.early = None

    # ------------------------------------------------------------ RESPONDING
    async def _respond(self, audio: bytes | None, text: str | None, heard_at: float, vad_ms: int,
                       early: asyncio.Task[str] | None) -> None:
        timings: dict[str, int] = {"vad_ms": vad_ms}
        ack: asyncio.Task[None] | None = None
        try:
            if audio is not None:
                if self.acks:
                    ack = asyncio.create_task(self._ack())
                try:
                    text = await early if early is not None else await self._transcribe(audio)
                except SpeechError as exc:
                    await self.send_json({"type": "error", "code": "stt_failed", "message": str(exc)})
                    return
                timings["stt_ms"] = _ms(heard_at)
                if not text:
                    if ack:
                        ack.cancel()
                    return
            else:
                timings["stt_ms"] = 0
            assert text is not None
            await self.send_json({"type": "turn", "speaker": "caller", "text": text, "state": self.conv.state,
                                  "idx": None})
            self.thinking = asyncio.create_task(self.conv.user(text))
            reply = await asyncio.shield(self.thinking)  # a barge-in stops the voice, never a half-run tool
            timings["llm_ms"], timings["tool_ms"] = reply.llm_ms, reply.tool_ms
            await self._events(reply)
            if ack is not None:
                await ack
            await self._say(reply, timings, heard_at)
        except asyncio.CancelledError:
            if ack is not None:
                ack.cancel()
            raise

    async def _events(self, reply: Reply) -> None:
        for ev in reply.tool_results:
            await self.send_json({"type": "tool", "tool": ev.name, "ok": ev.result.ok, "ms": ev.result.ms,
                                  "input": ev.args, "output": ev.result.data})
        await self.send_json({"type": "state", "state": reply.state})
        if reply.text:
            await self.send_json({"type": "turn", "speaker": "agent", "text": reply.text, "state": reply.state,
                                  "idx": reply.turn_idx})

    async def _say(self, reply: Reply, timings: dict[str, int], heard_at: float | None) -> None:
        """Speak the reply sentence by sentence; record the latency; end the call if the reply ended it."""
        voice = self.voice = _Voice()
        splitter = SentenceSplitter(early_first=True)
        sentences = splitter.feed(reply.text + " ") + splitter.flush()
        try:
            for sentence in sentences:
                await self.send_json({"type": "agent_text", "text": sentence, "final": False})
                voice.parts.append((sentence, voice.audio_s))
                t_tts = time.perf_counter()
                try:
                    async for chunk in self._audio(sentence):
                        if voice.started_at is None:
                            voice.started_at = time.perf_counter()
                            timings["tts_ms"] = _ms(t_tts)
                            if heard_at is not None:
                                timings["first_audio_ms"] = timings.get("vad_ms", 0) + _ms(heard_at)
                        voice.audio_s += len(chunk) / 2 / OUT_RATE
                        await self.send_audio(chunk)
                except SpeechError as exc:
                    await self.send_json({"type": "error", "code": "tts_failed", "message": str(exc)})
                    break
            await self.send_json({"type": "agent_text", "text": reply.text, "final": True})
            if heard_at is not None and reply.turn_idx is not None:
                await self._latency(reply.turn_idx, timings)
            if self.wait_playback and voice.started_at is not None:  # stay "speaking" until it has been heard
                await asyncio.sleep(max(0.0, voice.started_at + voice.audio_s + PLAYBACK_MARGIN_S
                                        - time.perf_counter()))
        except asyncio.CancelledError:
            if heard_at is not None and reply.turn_idx is not None:
                await asyncio.shield(self._latency(reply.turn_idx, timings))
            raise
        if reply.ended:
            await self.send_json({"type": "ended", "outcome": reply.outcome, "summary": self.conv.summary()})
            self.closed.set()

    async def _latency(self, idx: int, timings: dict[str, int]) -> None:
        values = {k: timings.get(k) for k in ("vad_ms", "stt_ms", "llm_ms", "tool_ms", "tts_ms", "first_audio_ms")}
        await self.conv.recorder.latency(idx, **values)
        await self.send_json({"type": "latency", "idx": idx, **values})

    async def _ack(self) -> None:
        """Said the instant the caller stops ("Okay."), while hearing and thinking still run: they know they were
        heard. It hides the wait; it is not counted as the reply's first audio."""
        text = self.acks[self.acks_said % len(self.acks)]
        key = self._cache_key(text)
        if key not in AUDIO_CACHE:  # not made yet: skip it rather than make the real reply wait behind it
            return
        self.acks_said += 1
        for chunk in AUDIO_CACHE[key]:
            await self.send_audio(chunk)

    def _cache_key(self, sentence: str) -> tuple[str, str, str, str]:
        return (self.tts.name, self.speaker, self.language, speakable(sentence))

    async def _audio(self, sentence: str) -> AsyncIterator[bytes]:
        """One sentence of voice; short lines that repeat (acks, the greeting) come from a small cache."""
        text = speakable(sentence)
        if not text:
            return
        key = self._cache_key(sentence)
        if key in AUDIO_CACHE:
            AUDIO_CACHE.move_to_end(key)
            for chunk in AUDIO_CACHE[key]:
                yield chunk
            return
        chunks: list[bytes] = []
        async for chunk in self.tts.synthesize(text, self.language, self.speaker):
            chunks.append(chunk)
            yield chunk
        if len(text) <= CACHE_MAX_CHARS:
            AUDIO_CACHE[key] = chunks
            while len(AUDIO_CACHE) > AUDIO_CACHE_SIZE:
                AUDIO_CACHE.popitem(last=False)

    async def _barge_in(self) -> None:
        """The caller talks over the agent: stop now, and remember only what they heard."""
        heard = self.voice.heard(time.perf_counter()) if self.voice else ""
        if self.reply is not None:
            self.reply.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self.reply
        await self.send_json({"type": "barge_in", "heard_text": heard})
        if self.clear is not None:
            await self.clear()
        if self.thinking is not None and not self.thinking.done():
            heard = ""  # cut off before the answer was even spoken: nothing of it was heard
            await self._wait_thinking()
        await self.conv.barge_in(heard)

    async def _wait_thinking(self) -> None:
        if self.thinking is not None and not self.thinking.done():
            with contextlib.suppress(Exception):
                await self.thinking
