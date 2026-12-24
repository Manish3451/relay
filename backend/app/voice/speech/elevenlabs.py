"""ElevenLabs TTS (paid; only with ELEVENLABS_API_KEY and TTS_PROVIDER=elevenlabs).

    POST https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/stream?output_format=pcm_24000
    xi-api-key: <key>      {"text", "model_id"}       → streamed 16-bit PCM at 24 kHz (the rate the call plays)
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx

from app.voice.speech.ports import SpeechError

URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice}/stream"


class ElevenLabsTTS:
    name = "elevenlabs"

    def __init__(self, api_key: str, voice_id: str, model: str = "eleven_flash_v2_5",
                 transport: httpx.AsyncBaseTransport | None = None):
        if not voice_id:
            raise ValueError("ELEVENLABS_VOICE_ID is required with TTS_PROVIDER=elevenlabs")
        self.voice_id, self.model = voice_id, model
        self.http = httpx.AsyncClient(headers={"xi-api-key": api_key}, timeout=30.0, transport=transport)

    async def synthesize(self, text: str, language: str = "en", voice: str | None = None) -> AsyncIterator[bytes]:
        body = {"text": text, "model_id": self.model}
        try:
            async with self.http.stream("POST", URL.format(voice=self.voice_id),
                                        params={"output_format": "pcm_24000"}, json=body) as r:
                r.raise_for_status()
                async for chunk in r.aiter_bytes():
                    if chunk:
                        yield chunk
        except httpx.HTTPError as exc:
            raise SpeechError(f"ElevenLabs TTS failed: {type(exc).__name__}") from exc

    async def aclose(self) -> None:
        await self.http.aclose()
