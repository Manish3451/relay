"""POST /v1/speech/prewake: public, so it must cap what strangers can spend on the GPU."""

import asyncio

from app.api.v1 import voice
from app.api.v1.voice import PREWAKE_COOLDOWN_S, PREWAKE_PER_DAY, _Prewake


def test_cooldown_then_daily_cap():
    p = _Prewake()
    assert p.allow(1000.0, "2027-01-02") is None
    assert p.allow(1000.0 + PREWAKE_COOLDOWN_S - 1, "2027-01-02") == "cooldown"
    t = 1000.0
    for _ in range(PREWAKE_PER_DAY - 1):
        t += PREWAKE_COOLDOWN_S
        assert p.allow(t, "2027-01-02") is None
    assert p.allow(t + PREWAKE_COOLDOWN_S, "2027-01-02") == "daily_cap"
    assert p.allow(t + 2 * PREWAKE_COOLDOWN_S, "2027-01-03") is None  # a new day resets the count


async def test_no_sleeping_gpu_means_nothing_to_wake(client):
    r = await client.post("/v1/speech/prewake")  # no login
    assert r.status_code == 202 and r.json() == {"started": False, "reason": "not_needed"}


async def test_a_visitor_wakes_the_gpu_without_logging_in(client, monkeypatch):
    from app.core.config import get_settings

    gpu = get_settings().model_copy(update={"stt_provider": "speech", "tts_provider": "speech",
                                            "speech_url": "https://example--speech.modal.run"})
    woken: list[str] = []

    async def fake_wake(url, headers):
        woken.append(url)

    monkeypatch.setattr(voice, "get_settings", lambda: gpu)
    monkeypatch.setattr(voice, "_wake_gpu", fake_wake)
    monkeypatch.setattr(voice, "_prewake", _Prewake())
    first = (await client.post("/v1/speech/prewake")).json()
    second = (await client.post("/v1/speech/prewake")).json()
    await asyncio.sleep(0)
    assert first == {"started": True, "reason": None}
    assert second == {"started": False, "reason": "cooldown"}
    assert woken == ["https://example--speech.modal.run"]
