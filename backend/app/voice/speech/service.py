"""Our own speech service: earshot-speech on Modal (GPU), the same HTTP API Earshot's speech_client uses.

    POST {SPEECH_URL}/stt?style=mixed&language=English   body: a WAV file        → {"text", "ms", ...}
    POST {SPEECH_URL}/tts   {"text", "language", "voice"}                         → streamed PCM 16-bit 24 kHz
    GET  {SPEECH_URL}/health                                                      → {"stt", "tts", "device"}
    header x-speech-token: SPEECH_TOKEN (shared secret)

Each call costs GPU time, so this adapter is only used when STT_PROVIDER / TTS_PROVIDER = speech.
"""

from __future__ import annotations

import io
import wave
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.voice.speech.ports import IN_RATE, SpeechError, Transcript

# The agent spec names a voice by character; the service names its speakers. English = Kokoro, Hindi = Maya 2.
VOICES = {
    ("en", "warm-female"): "af_heart",
    ("en", "calm-male"): "am_michael",
    ("hi", "warm-female"): "Nivedita",
    ("hi", "calm-male"): "Abhay",
}
LANGUAGE = {"en": "English", "hi": "Hindi"}


def to_wav(pcm: bytes, rate: int = IN_RATE) -> bytes:
    """Raw 16-bit mono PCM → a WAV file in memory (the transcriber takes a file)."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


class _Client:
    def __init__(self, url: str, headers: dict[str, str], transport: httpx.AsyncBaseTransport | None = None):
        self.http = httpx.AsyncClient(base_url=url.rstrip("/"), headers=headers, timeout=30.0, transport=transport)

    async def health(self, timeout: float = 5.0) -> dict[str, Any]:
        r = await self.http.get("/health", timeout=timeout)
        r.raise_for_status()
        return r.json()

    async def aclose(self) -> None:
        await self.http.aclose()


class ServiceSTT(_Client):
    name = "speech"

    async def transcribe(self, pcm16k: bytes, language: str = "en") -> Transcript:
        try:
            r = await self.http.post("/stt", params={"style": "mixed", "language": LANGUAGE.get(language, "English")},
                                     content=to_wav(pcm16k))
            r.raise_for_status()
        except httpx.HTTPError as exc:
            raise SpeechError(f"speech service STT failed: {type(exc).__name__}") from exc
        out = r.json()
        return Transcript(" ".join((out.get("text") or "").split()), float(out.get("ms") or 0.0))


class ServiceTTS(_Client):
    name = "speech"

    async def synthesize(self, text: str, language: str = "en", voice: str | None = None) -> AsyncIterator[bytes]:
        body: dict[str, Any] = {"text": text, "language": language}
        speaker = VOICES.get((language, voice or "warm-female"))
        if speaker:
            body["voice"] = speaker
        try:
            async with self.http.stream("POST", "/tts", json=body) as r:
                r.raise_for_status()
                async for chunk in r.aiter_bytes():
                    if chunk:
                        yield chunk
        except httpx.HTTPError as exc:
            raise SpeechError(f"speech service TTS failed: {type(exc).__name__}") from exc
