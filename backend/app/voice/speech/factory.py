"""Which ears and which voice a call gets. The deployment's setting is the ceiling, the agent picks within it:

    STT_PROVIDER=fake (default)  → always fake, whatever the agent asks (no GPU, no paid call by accident)
    STT_PROVIDER=speech          → our GPU service; or Deepgram if the agent asks for it AND a key is set
    STT_PROVIDER=deepgram        → Deepgram (refused at startup without DEEPGRAM_API_KEY)

Same rule for TTS (fake | speech | elevenlabs).
"""

from __future__ import annotations

from app.core.config import Settings
from app.schemas.agent_spec import VoiceSettings
from app.voice.speech.deepgram import DeepgramSTT
from app.voice.speech.elevenlabs import ElevenLabsTTS
from app.voice.speech.fake import FakeSTT, FakeTTS
from app.voice.speech.ports import STT, TTS
from app.voice.speech.service import ServiceSTT, ServiceTTS


class ProviderNotConfigured(RuntimeError):
    """A paid or remote provider was chosen but its key is missing."""


def check_providers(settings: Settings) -> None:
    """Called at startup: a provider switched on without its key stops the app, never falls back silently."""
    if settings.stt_provider == "deepgram" and not settings.deepgram_api_key:
        raise ProviderNotConfigured("STT_PROVIDER=deepgram needs DEEPGRAM_API_KEY")
    if settings.tts_provider == "elevenlabs" and not (settings.elevenlabs_api_key and settings.elevenlabs_voice_id):
        raise ProviderNotConfigured("TTS_PROVIDER=elevenlabs needs ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID")


def stt_name(settings: Settings, voice: VoiceSettings) -> str:
    if settings.stt_provider == "fake" or voice.stt == "fake":
        return "fake"
    if voice.stt == "deepgram" and settings.deepgram_api_key:
        return "deepgram"
    return settings.stt_provider


def tts_name(settings: Settings, voice: VoiceSettings) -> str:
    if settings.tts_provider == "fake" or voice.tts == "fake":
        return "fake"
    if voice.tts == "elevenlabs" and settings.elevenlabs_api_key and settings.elevenlabs_voice_id:
        return "elevenlabs"
    return settings.tts_provider


def build_stt(settings: Settings, voice: VoiceSettings) -> STT:
    check_providers(settings)
    name = stt_name(settings, voice)
    if name == "speech":
        return ServiceSTT(settings.speech_url, settings.speech_headers())
    if name == "deepgram":
        assert settings.deepgram_api_key is not None
        return DeepgramSTT(settings.deepgram_api_key.get_secret_value())
    return FakeSTT()


def build_tts(settings: Settings, voice: VoiceSettings) -> TTS:
    check_providers(settings)
    name = tts_name(settings, voice)
    if name == "speech":
        return ServiceTTS(settings.speech_url, settings.speech_headers())
    if name == "elevenlabs":
        assert settings.elevenlabs_api_key is not None
        return ElevenLabsTTS(settings.elevenlabs_api_key.get_secret_value(), settings.elevenlabs_voice_id)
    return FakeTTS()
