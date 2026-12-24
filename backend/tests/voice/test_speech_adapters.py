"""Speech adapters behind one contract (mocked HTTP only: no GPU, no paid call), and the provider rules."""

from __future__ import annotations

import httpx
import pytest
import respx

from app.core.config import Settings
from app.schemas.agent_spec import VoiceSettings
from app.voice.speech.deepgram import DeepgramSTT
from app.voice.speech.elevenlabs import ElevenLabsTTS
from app.voice.speech.factory import ProviderNotConfigured, build_stt, build_tts, stt_name, tts_name
from app.voice.speech.fake import FakeSTT, FakeTTS
from app.voice.speech.ports import SpeechError
from app.voice.speech.service import ServiceSTT, ServiceTTS

PCM = b"\x01\x00" * 1600


async def _collect(tts, text: str = "Hello there.") -> bytes:
    return b"".join([c async for c in tts.synthesize(text, "en", "warm-female")])


async def test_fake_speech_contract() -> None:
    stt = FakeSTT()
    assert (await stt.transcribe(PCM)).text == ""
    stt.hear("book me in")
    assert (await stt.transcribe(PCM)).text == "book me in"
    audio = await _collect(FakeTTS(), "Twelve chars")
    assert len(audio) == 12 * 60 * 24 * 2  # 60 ms of 24 kHz 16-bit silence per character


@respx.mock
async def test_speech_service_adapter() -> None:
    stt_route = respx.post("http://speech.test/stt").mock(return_value=httpx.Response(200, json={
        "text": "  hello   there ", "ms": 81.0}))
    tts_route = respx.post("http://speech.test/tts").mock(return_value=httpx.Response(200, content=b"\x00" * 960))
    stt = ServiceSTT("http://speech.test", {"x-speech-token": "t"})
    got = await stt.transcribe(PCM)
    assert got.text == "hello there" and got.ms == 81.0
    req = stt_route.calls[0].request
    assert req.headers["x-speech-token"] == "t" and req.content[:4] == b"RIFF"
    assert req.url.params["language"] == "English"
    assert await _collect(ServiceTTS("http://speech.test", {})) == b"\x00" * 960
    assert tts_route.calls[0].request.read() == b'{"text":"Hello there.","language":"en","voice":"af_heart"}'


@respx.mock
async def test_speech_service_down_is_a_speech_error() -> None:
    respx.post("http://speech.test/stt").mock(return_value=httpx.Response(503))
    with pytest.raises(SpeechError):
        await ServiceSTT("http://speech.test", {}).transcribe(PCM)


@respx.mock
async def test_deepgram_adapter() -> None:
    route = respx.post("https://api.deepgram.com/v1/listen").mock(return_value=httpx.Response(200, json={
        "results": {"channels": [{"alternatives": [{"transcript": "four thirty please"}]}]}}))
    got = await DeepgramSTT("dg-key").transcribe(PCM)
    assert got.text == "four thirty please"
    req = route.calls[0].request
    assert req.headers["authorization"] == "Token dg-key" and req.url.params["sample_rate"] == "16000"


@respx.mock
async def test_elevenlabs_adapter() -> None:
    route = respx.post("https://api.elevenlabs.io/v1/text-to-speech/v1/stream").mock(
        return_value=httpx.Response(200, content=b"\x01\x02" * 100))
    assert await _collect(ElevenLabsTTS("el-key", "v1")) == b"\x01\x02" * 100
    req = route.calls[0].request
    assert req.headers["xi-api-key"] == "el-key" and req.url.params["output_format"] == "pcm_24000"


def test_deployment_setting_is_the_ceiling() -> None:
    off = Settings(stt_provider="fake", tts_provider="fake")
    paid = VoiceSettings(stt="deepgram", tts="elevenlabs")
    assert (stt_name(off, paid), tts_name(off, paid)) == ("fake", "fake")  # agents cannot switch on paid speech
    gpu = Settings(stt_provider="speech", tts_provider="speech")
    assert (stt_name(gpu, paid), tts_name(gpu, paid)) == ("speech", "speech")  # no keys: stays on our GPU
    keyed = Settings(stt_provider="speech", tts_provider="speech", deepgram_api_key="k", elevenlabs_api_key="k",
                     elevenlabs_voice_id="v")
    assert (stt_name(keyed, paid), tts_name(keyed, paid)) == ("deepgram", "elevenlabs")
    assert isinstance(build_stt(off, paid), FakeSTT) and isinstance(build_tts(off, paid), FakeTTS)


def test_paid_provider_without_key_stops_startup() -> None:
    with pytest.raises(ProviderNotConfigured):
        build_stt(Settings(stt_provider="deepgram"), VoiceSettings())
    with pytest.raises(ProviderNotConfigured):
        build_tts(Settings(tts_provider="elevenlabs"), VoiceSettings())


def test_misspelt_provider_is_refused() -> None:
    with pytest.raises(ValueError):
        Settings(stt_provider="deepgramm")
