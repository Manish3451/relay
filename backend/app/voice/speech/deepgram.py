"""Deepgram STT (paid; only with DEEPGRAM_API_KEY and STT_PROVIDER=deepgram).

    POST https://api.deepgram.com/v1/listen?model=nova-3&encoding=linear16&sample_rate=16000&smart_format=true
    Authorization: Token <key>      body: raw 16-bit PCM
    → {"results": {"channels": [{"alternatives": [{"transcript": "..."}]}]}}
"""

from __future__ import annotations

import time

import httpx

from app.voice.speech.ports import IN_RATE, SpeechError, Transcript

URL = "https://api.deepgram.com/v1/listen"
LANG = {"en": "en", "hi": "hi"}


class DeepgramSTT:
    name = "deepgram"

    def __init__(self, api_key: str, model: str = "nova-3", transport: httpx.AsyncBaseTransport | None = None):
        self.model = model
        self.http = httpx.AsyncClient(headers={"Authorization": f"Token {api_key}"}, timeout=15.0, transport=transport)

    async def transcribe(self, pcm16k: bytes, language: str = "en") -> Transcript:
        params = {"model": self.model, "encoding": "linear16", "sample_rate": str(IN_RATE), "channels": "1",
                  "smart_format": "true", "language": LANG.get(language, "en")}
        t = time.perf_counter()
        try:
            r = await self.http.post(URL, params=params, content=pcm16k,
                                     headers={"Content-Type": "application/octet-stream"})
            r.raise_for_status()
            alt = r.json()["results"]["channels"][0]["alternatives"][0]
        except (httpx.HTTPError, KeyError, IndexError) as exc:
            raise SpeechError(f"Deepgram STT failed: {type(exc).__name__}") from exc
        return Transcript((alt.get("transcript") or "").strip(), round((time.perf_counter() - t) * 1000, 1))

    async def aclose(self) -> None:
        await self.http.aclose()
