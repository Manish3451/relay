"""Twilio: real phone calls (PAID; only with TELEPHONY_PROVIDER=twilio and TWILIO_* keys). Nothing here runs by
default, and the tests only use mocked HTTP.

    outbound   TwilioDialer.dial() ── POST /2010-04-01/Accounts/{sid}/Calls.json (To, From, Url, StatusCallback)
    both ways  Twilio ── POST /telephony/twilio/voice ──► TwiML <Connect><Stream url="wss://…/stream">
               Twilio ══ WS /telephony/twilio/stream ══ JSON frames, audio = base64 G.711 mu-law, 8 kHz mono
    every request from Twilio carries X-Twilio-Signature: checked here (HMAC-SHA1 with the auth token)

The call session works on 16 kHz in / 24 kHz out, so this file converts: mu-law 8 kHz → PCM 16 kHz, and
PCM 24 kHz → mu-law 8 kHz.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
from datetime import datetime, timedelta
from urllib.parse import urlencode

import httpx
import numpy as np

from app.core.config import Settings
from app.telephony.dialer import DialRequest, DialStart

API = "https://api.twilio.com/2010-04-01"
EXTRA_RING_S = 120  # Twilio's status callback settles the try; this is only the scheduler's safety net


# ---------------------------------------------------------------- audio: G.711 mu-law and resampling
_BIAS, _CLIP = 0x84, 32635


def ulaw_decode(data: bytes) -> np.ndarray:
    """G.711 mu-law bytes → int16 samples."""
    u = ~np.frombuffer(data, np.uint8).astype(np.int32) & 0xFF
    sign, exponent, mantissa = u & 0x80, (u >> 4) & 0x07, u & 0x0F
    sample = (((mantissa << 3) + _BIAS) << exponent) - _BIAS
    return np.where(sign != 0, -sample, sample).astype(np.int16)


def ulaw_encode(samples: np.ndarray) -> bytes:
    """int16 samples → G.711 mu-law bytes."""
    s = samples.astype(np.int32)
    sign = np.where(s < 0, 0x80, 0)
    s = np.minimum(np.abs(s), _CLIP) + _BIAS
    exponent = np.floor(np.log2(s)).astype(np.int32) - 7
    exponent = np.clip(exponent, 0, 7)
    mantissa = (s >> (exponent + 3)) & 0x0F
    return (~(sign | (exponent << 4) | mantissa) & 0xFF).astype(np.uint8).tobytes()


def twilio_to_pcm16k(payload_b64: str) -> bytes:
    """One Twilio media frame → PCM 16 kHz (linear interpolation 8 → 16 kHz)."""
    x = ulaw_decode(base64.b64decode(payload_b64)).astype(np.float32)
    if len(x) == 0:
        return b""
    t_out = np.arange(len(x) * 2) / 2
    return np.interp(t_out, np.arange(len(x)), x).astype(np.int16).tobytes()


def pcm24k_to_twilio(pcm: bytes) -> str:
    """Agent audio, PCM 24 kHz → base64 mu-law 8 kHz. Averaging each 3 samples is a simple low-pass + decimate."""
    x = np.frombuffer(pcm[: len(pcm) - len(pcm) % 6], np.int16).astype(np.float32)
    down = x.reshape(-1, 3).mean(axis=1) if len(x) else x
    return base64.b64encode(ulaw_encode(down.astype(np.int16))).decode()


# ---------------------------------------------------------------- request signatures
def signature(auth_token: str, url: str, params: dict[str, str]) -> str:
    """Twilio's X-Twilio-Signature: base64(HMAC-SHA1(token, url + every POST param name+value, sorted by name))."""
    data = url + "".join(f"{k}{params[k]}" for k in sorted(params))
    return base64.b64encode(hmac.new(auth_token.encode(), data.encode(), hashlib.sha1).digest()).decode()


def valid_signature(auth_token: str, url: str, params: dict[str, str], given: str | None) -> bool:
    return bool(given) and hmac.compare_digest(signature(auth_token, url, params), given or "")


# ---------------------------------------------------------------- the dialer
class TwilioDialer:
    name = "twilio"

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        if not (settings.twilio_account_sid and settings.twilio_auth_token and settings.twilio_from_number):
            raise RuntimeError("TELEPHONY_PROVIDER=twilio needs TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN and "
                               "TWILIO_FROM_NUMBER")
        self.settings = settings
        self.http = httpx.AsyncClient(auth=(settings.twilio_account_sid,
                                            settings.twilio_auth_token.get_secret_value()),
                                      timeout=15.0, transport=transport)

    async def dial(self, request: DialRequest, now: datetime) -> DialStart:
        base = self.settings.public_base_url.rstrip("/")
        query = urlencode({"attempt": str(request.attempt_id)})
        form = {
            "To": request.to_number,
            "From": self.settings.twilio_from_number,
            "Url": f"{base}/telephony/twilio/voice?{query}",
            "StatusCallback": f"{base}/telephony/twilio/status?{query}",
            "StatusCallbackEvent": "answered completed",
            "Timeout": str(self.settings.ring_timeout_s),
        }
        try:
            r = await self.http.post(f"{API}/Accounts/{self.settings.twilio_account_sid}/Calls.json", data=form)
        except httpx.HTTPError as exc:
            return DialStart(result="failed", reason=f"twilio unreachable: {type(exc).__name__}")
        if r.status_code >= 400:
            return DialStart(result="failed", reason=f"twilio refused: HTTP {r.status_code}")
        return DialStart(result="ringing", provider_sid=r.json().get("sid"),
                         ring_expires_at=now + timedelta(seconds=self.settings.ring_timeout_s + EXTRA_RING_S))
