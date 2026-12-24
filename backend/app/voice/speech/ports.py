"""Speech ports: the two fixed shapes a call uses to hear and to speak. Adapters plug in behind them.

    caller audio ─► STT.transcribe(pcm 16 kHz) ─► text          text ─► TTS.synthesize(sentence) ─► pcm 24 kHz chunks
                    fake | speech | deepgram                                 fake | speech | elevenlabs

"speech" = our own GPU service, earshot-speech on Modal (Maya Transcribe + Maya 2 / Kokoro).
Every adapter passes the same contract tests (tests/voice/test_speech_adapters.py) before it is used.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol

IN_RATE = 16_000  # what STT takes: 16-bit mono PCM
OUT_RATE = 24_000  # what TTS gives back: 16-bit mono PCM


@dataclass(frozen=True)
class Transcript:
    text: str
    ms: float  # time the provider took


class STT(Protocol):
    name: str

    async def transcribe(self, pcm16k: bytes, language: str = "en") -> Transcript: ...

    async def aclose(self) -> None: ...


class TTS(Protocol):
    name: str

    def synthesize(self, text: str, language: str = "en", voice: str | None = None) -> AsyncIterator[bytes]:
        """One sentence → 16-bit mono PCM at 24 kHz, chunk by chunk as it is made."""
        ...

    async def aclose(self) -> None: ...


class SpeechError(RuntimeError):
    """The speech provider failed (down, refused, timed out). The session tells the caller and keeps going."""
