"""Fake speech: no model, no network, free. The default (STT_PROVIDER=fake, TTS_PROVIDER=fake).

FakeSTT hears whatever a test queued with hear("..."), else nothing (an empty transcript is ignored by the
session). FakeTTS answers with SILENCE whose length follows the text (about 60 ms per character), so the timing
logic (how much was heard before a barge-in) behaves as it would with a real voice.
"""

from __future__ import annotations

from collections import deque
from collections.abc import AsyncIterator

from app.voice.speech.ports import OUT_RATE, Transcript

MS_PER_CHAR = 60
CHUNK_MS = 100


class FakeSTT:
    name = "fake"

    def __init__(self) -> None:
        self._queue: deque[str] = deque()

    def hear(self, text: str) -> None:
        """Queue what the next transcription will return (tests, and local UI work without a GPU)."""
        self._queue.append(text)

    async def transcribe(self, pcm16k: bytes, language: str = "en") -> Transcript:
        return Transcript(self._queue.popleft() if self._queue else "", 0.0)

    async def aclose(self) -> None:
        return None


class FakeTTS:
    name = "fake"

    async def synthesize(self, text: str, language: str = "en", voice: str | None = None) -> AsyncIterator[bytes]:
        total = max(1, len(text)) * MS_PER_CHAR * OUT_RATE // 1000  # samples
        step = CHUNK_MS * OUT_RATE // 1000
        for start in range(0, total, step):
            yield b"\x00\x00" * min(step, total - start)

    async def aclose(self) -> None:
        return None
