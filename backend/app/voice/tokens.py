"""Short-lived signed tickets for a call's WebSocket: the browser cannot send a login header on a WebSocket, so
the API hands out a ticket (after checking the login) and the socket accepts only that ticket.

    POST /v1/agents/{id}/test-call ──► "eyJ...payload.signature"  (HMAC-SHA256, expires in 2 minutes)
    WS /ws/call/<ticket> ──► verify(ticket) ──► CallSpec claims, or refused

The key is derived from server-only settings (the database URL holds the database password), so every copy of the
app agrees on it without a new secret to manage, and nobody outside the server can mint a ticket.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any

from app.core.config import Settings

TTL_S = 120


class BadToken(ValueError):
    pass


def _key(settings: Settings) -> bytes:
    material = settings.database_url + (settings.supabase_jwt_secret.get_secret_value()
                                        if settings.supabase_jwt_secret else "")
    return hashlib.sha256(b"relay-call-ticket\x00" + material.encode()).digest()


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign(claims: dict[str, Any], settings: Settings, ttl_s: int = TTL_S, now: float | None = None) -> str:
    body = _b64(json.dumps({**claims, "exp": int((now or time.time()) + ttl_s)}, separators=(",", ":")).encode())
    sig = _b64(hmac.new(_key(settings), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def verify(token: str, settings: Settings, now: float | None = None) -> dict[str, Any]:
    try:
        body, sig = token.split(".")
    except ValueError as exc:
        raise BadToken("malformed ticket") from exc
    expected = _b64(hmac.new(_key(settings), body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, expected):
        raise BadToken("bad signature")
    try:
        claims = json.loads(_unb64(body))
    except (ValueError, json.JSONDecodeError) as exc:
        raise BadToken("malformed ticket") from exc
    if int(claims.get("exp", 0)) < (now or time.time()):
        raise BadToken("ticket expired")
    return claims
