"""Twilio pieces that need no account: the phone audio codec, request signatures, the dialer (mocked HTTP),
and the webhook routes staying shut while Twilio is off."""

from __future__ import annotations

import base64
import hashlib
import hmac
import uuid
from datetime import UTC, datetime

import httpx
import numpy as np
import pytest

from app.core.config import Settings
from app.telephony.dialer import DialRequest
from app.telephony.twilio import (
    TwilioDialer,
    pcm24k_to_twilio,
    signature,
    twilio_to_pcm16k,
    ulaw_decode,
    ulaw_encode,
    valid_signature,
)
from app.voice import tokens

KEYS = dict(telephony_provider="twilio", twilio_account_sid="AC123", twilio_auth_token="tok",
            twilio_from_number="+15550001111", public_base_url="https://relay.test")


def test_mulaw_round_trip_is_close() -> None:
    x = (np.sin(np.linspace(0, 20, 800)) * 12000).astype(np.int16)
    back = ulaw_decode(ulaw_encode(x)).astype(np.int32)
    assert np.max(np.abs(back - x)) <= 0.04 * 12000 + 16  # mu-law keeps about 2-3 % error at this level
    assert ulaw_encode(np.zeros(4, np.int16)) == b"\xff" * 4  # mu-law silence


def test_frame_sizes() -> None:
    frame = base64.b64encode(b"\xff" * 160).decode()  # 20 ms at 8 kHz
    assert len(twilio_to_pcm16k(frame)) == 320 * 2  # 20 ms at 16 kHz, 16-bit
    assert len(base64.b64decode(pcm24k_to_twilio(b"\x00\x00" * 480))) == 160  # 20 ms at 24 kHz → 160 bytes


def test_signature_follows_twilio_rule() -> None:
    # Twilio's rule: full URL, then each POST param name+value sorted by name, HMAC-SHA1 with the auth token, base64.
    url = "https://relay.test/telephony/twilio/voice?attempt=1"
    params = {"To": "+18005551212", "CallSid": "CA1", "From": "+12349013030"}
    raw = url + "CallSidCA1" + "From+12349013030" + "To+18005551212"
    expected = base64.b64encode(hmac.new(b"12345", raw.encode(), hashlib.sha1).digest()).decode()
    assert signature("12345", url, params) == expected
    assert valid_signature("12345", url, params, expected)
    assert not valid_signature("12345", url, {**params, "To": "+1999"}, expected)  # tampered form
    assert not valid_signature("12345", url + "2", params, expected)  # another URL
    assert not valid_signature("12345", url, params, None)


def _request() -> DialRequest:
    return DialRequest(attempt_id=uuid.uuid4(), scheduled_call_id=uuid.uuid4(), org_id=uuid.uuid4(),
                       agent_id=uuid.uuid4(), contact_id=uuid.uuid4(), to_number="+15557654321", purpose="reminder")


async def test_dialer_posts_the_call() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(201, json={"sid": "CA42"})

    req, now = _request(), datetime(2026, 12, 21, 14, 0, tzinfo=UTC)
    start = await TwilioDialer(Settings(**KEYS), transport=httpx.MockTransport(handler)).dial(req, now)
    assert start.result == "ringing" and start.provider_sid == "CA42" and start.ring_expires_at > now
    sent = dict(httpx.QueryParams(seen[0].content.decode()))
    assert seen[0].url.path == "/2010-04-01/Accounts/AC123/Calls.json"
    assert sent["To"] == "+15557654321" and sent["From"] == "+15550001111"
    assert sent["Url"] == f"https://relay.test/telephony/twilio/voice?attempt={req.attempt_id}"


async def test_dialer_failure_is_a_result_not_a_crash() -> None:
    refused = TwilioDialer(Settings(**KEYS), transport=httpx.MockTransport(lambda r: httpx.Response(400)))
    assert (await refused.dial(_request(), datetime.now(UTC))).result == "failed"

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    unreachable = TwilioDialer(Settings(**KEYS), transport=httpx.MockTransport(down))
    start = await unreachable.dial(_request(), datetime.now(UTC))
    assert start.result == "failed" and "unreachable" in start.reason


def test_dialer_needs_keys() -> None:
    with pytest.raises(RuntimeError):
        TwilioDialer(Settings(telephony_provider="twilio"))


async def test_webhooks_are_shut_while_twilio_is_off(client) -> None:
    for path in ("/telephony/twilio/voice", f"/telephony/twilio/status?attempt={uuid.uuid4()}"):
        r = await client.post(path, data={"CallSid": "CA1"})
        assert r.status_code == 503 and r.json()["error"]["code"] == "paid_provider_off"


def test_call_tickets() -> None:
    s = Settings()
    ticket = tokens.sign({"call_id": "c1"}, s, ttl_s=60, now=1000)
    assert tokens.verify(ticket, s, now=1030)["call_id"] == "c1"
    with pytest.raises(tokens.BadToken):
        tokens.verify(ticket, s, now=1061)  # expired
    body, sig = ticket.split(".")
    forged = base64.urlsafe_b64encode(b'{"call_id":"c2","exp":99999}').decode().rstrip("=")
    with pytest.raises(tokens.BadToken):
        tokens.verify(f"{forged}.{sig}", s, now=1030)
    with pytest.raises(tokens.BadToken):
        tokens.verify("not-a-ticket", s)
