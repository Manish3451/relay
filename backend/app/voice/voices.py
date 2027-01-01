"""Every voice an agent can use: the speakers the earshot-speech GPU allows (its server refuses any other name).

    id          what the agent spec stores and the speech service is sent ("af_heart")
    model       Kokoro-82M: English only, US or UK accent · Maya 2: Hindi and Indian English
    languages   which agent languages it can speak

    agent spec voice ──► speaker_for(language, voice) ──► POST /tts {"voice": "af_heart"}

Older agents saved a character instead of a speaker ("warm-female", "calm-male"); LEGACY maps them, so they keep
the voice they had. A voice that can't speak the agent's language (a Kokoro voice on a Hindi agent) falls back to
the Maya 2 voice of the same gender.

Samples: frontend/public/voices/<id>.wav, made once by scripts/make_voice_samples.py (GPU minutes).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Voice:
    id: str
    name: str
    gender: str  # female | male
    accent: str  # US | UK | India
    model: str  # Kokoro | Maya 2
    languages: tuple[str, ...]

    def public(self) -> dict[str, object]:
        return asdict(self) | {"sample_url": f"/voices/{self.id}.wav"}


VOICES: tuple[Voice, ...] = (
    Voice("af_heart", "Heart", "female", "US", "Kokoro", ("en",)),
    Voice("af_bella", "Bella", "female", "US", "Kokoro", ("en",)),
    Voice("am_michael", "Michael", "male", "US", "Kokoro", ("en",)),
    Voice("am_fenrir", "Fenrir", "male", "US", "Kokoro", ("en",)),
    Voice("bf_emma", "Emma", "female", "UK", "Kokoro", ("en",)),
    Voice("bm_george", "George", "male", "UK", "Kokoro", ("en",)),
    Voice("Nivedita", "Nivedita", "female", "India", "Maya 2", ("hi", "en")),
    Voice("Abhay", "Abhay", "male", "India", "Maya 2", ("hi", "en")),
)
BY_ID = {v.id: v for v in VOICES}
LEGACY = {"warm-female": "af_heart", "calm-male": "am_michael"}
DEFAULT = "af_heart"
HINDI = {"female": "Nivedita", "male": "Abhay"}


def known(voice: str) -> bool:
    return voice in BY_ID or voice in LEGACY


def speaker_for(language: str, voice: str | None) -> str:
    """The speaker name to send the speech service for this agent's language and saved voice."""
    v = BY_ID.get(LEGACY.get(voice or "", voice or "")) or BY_ID[DEFAULT]
    if language in v.languages:
        return v.id
    if language == "hi":
        return HINDI[v.gender]
    return DEFAULT
