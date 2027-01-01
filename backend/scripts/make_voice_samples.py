"""Record one short sample per voice for the voice picker: frontend/public/voices/<id>.wav.

PAID: it uses the earshot-speech GPU (about a minute if it is awake; up to ~2 more if it has to wake up).
Run once, and again only when the voice list changes:

    cd backend && SPEECH_URL=https://...modal.run SPEECH_TOKEN=... uv run python scripts/make_voice_samples.py

    for each voice ─► POST /tts {"text", "language", "voice"} ─► raw 16-bit PCM ─► WAV file
"""

from __future__ import annotations

import asyncio
import sys
import wave
from pathlib import Path

import httpx

from app.core.config import get_settings
from app.voice.voices import VOICES

OUT = Path(__file__).resolve().parents[2] / "frontend" / "public" / "voices"
# Same line for every English voice so they compare fairly; it has a question, a number and a smile in it.
EN = "Hi, thanks for calling! I can fit you in on Thursday at four thirty. Does that work for you?"
HI = {"female": "नमस्ते! मैं आपको गुरुवार शाम साढ़े चार बजे का समय दे सकती हूँ। क्या यह ठीक रहेगा?",
      "male": "नमस्ते! मैं आपको गुरुवार शाम साढ़े चार बजे का समय दे सकता हूँ। क्या यह ठीक रहेगा?"}


async def main() -> int:
    s = get_settings()
    OUT.mkdir(parents=True, exist_ok=True)
    async with httpx.AsyncClient(base_url=s.speech_url, headers=s.speech_headers(), timeout=300) as http:
        print("waking the speech service…", flush=True)
        (await http.get("/health")).raise_for_status()
        for v in VOICES:
            language, text = ("hi", HI[v.gender]) if "hi" in v.languages else ("en", EN)
            r = await http.post("/tts", json={"text": text, "language": language, "voice": v.id})
            r.raise_for_status()
            rate = int(r.headers.get("X-Sample-Rate", "24000"))
            with wave.open(str(OUT / f"{v.id}.wav"), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(rate)
                w.writeframes(r.content)
            print(f"{v.id:10} {len(r.content) / 2 / rate:4.1f} s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
