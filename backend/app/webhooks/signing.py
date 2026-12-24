"""How a business checks that a webhook really came from Relay (the same scheme Stripe uses).

    header  X-Relay-Signature: t=1767000000,v1=<hex HMAC-SHA256(signing_secret, "1767000000.<raw body>")>

The receiver recomputes the HMAC with its copy of the secret and compares; the timestamp inside the signed text
stops an old, captured request from being replayed later (reject t older than a few minutes).
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

TOLERANCE_S = 300


def new_secret() -> str:
    return "whsec_" + secrets.token_urlsafe(32)


def sign(secret: str, body: bytes, timestamp: int) -> str:
    mac = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={mac}"


def verify(secret: str, body: bytes, header: str, now: int) -> bool:
    try:
        parts = dict(p.split("=", 1) for p in header.split(","))
        timestamp = int(parts["t"])
    except (ValueError, KeyError):
        return False
    if abs(now - timestamp) > TOLERANCE_S:
        return False
    return hmac.compare_digest(sign(secret, body, timestamp), header)
