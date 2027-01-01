"""Which speaker the speech service is asked for, from the agent's language and saved voice."""

import pytest
from pydantic import ValidationError

from app.schemas.agent_spec import VoiceSettings
from app.voice.voices import VOICES, speaker_for


@pytest.mark.parametrize(("language", "voice", "speaker"), [
    ("en", "bf_emma", "bf_emma"),          # a Kokoro voice, English agent: as picked
    ("en", "Nivedita", "Nivedita"),        # Maya 2 speaks English too (Indian accent)
    ("hi", "Abhay", "Abhay"),
    ("hi", "bm_george", "Abhay"),          # Kokoro can't speak Hindi: the Maya 2 voice of the same gender
    ("hi", "af_bella", "Nivedita"),
    ("en", "warm-female", "af_heart"),     # agents saved before the voice list keep their voice
    ("en", "calm-male", "am_michael"),
    ("hi", "calm-male", "Abhay"),
    ("en", None, "af_heart"),
])
def test_speaker_for(language: str, voice: str | None, speaker: str) -> None:
    assert speaker_for(language, voice) == speaker


def test_only_voices_the_speech_service_allows() -> None:
    # earshot-speech's server.py SPEAKERS: anything else is refused with a 400 mid-call
    allowed = {"Nivedita", "Abhay", "af_heart", "af_bella", "am_michael", "am_fenrir", "bf_emma", "bm_george"}
    assert {v.id for v in VOICES} == allowed
    with pytest.raises(ValidationError):
        VoiceSettings(voice="am_adam")
    assert VoiceSettings().voice == "af_heart"


async def test_voices_endpoint_lists_them_with_samples(client, org_headers) -> None:
    r = await client.get("/v1/voices", headers=org_headers)
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) == 8 and rows[0]["sample_url"] == "/voices/af_heart.wav"
