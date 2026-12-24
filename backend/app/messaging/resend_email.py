"""Resend email (EMAIL_PROVIDER=resend). Only on with RESEND_API_KEY."""

from __future__ import annotations

import httpx

from app.messaging.port import Channel, SendResult

API = "https://api.resend.com/emails"


class ResendEmail:
    def __init__(self, api_key: str, sender: str, transport: httpx.AsyncBaseTransport | None = None):
        self.sender = sender
        self._client = httpx.AsyncClient(timeout=10.0, transport=transport,
                                         headers={"Authorization": f"Bearer {api_key}"})

    async def send(self, channel: Channel, to: str, body: str, subject: str = "") -> SendResult:
        try:
            r = await self._client.post(API, json={"from": self.sender, "to": [to], "subject": subject or "Message",
                                                   "text": body})
        except httpx.HTTPError as exc:
            return SendResult("failed", "resend", error=type(exc).__name__)
        if r.status_code >= 400:
            return SendResult("failed", "resend", error=f"HTTP {r.status_code}: {r.text[:200]}")
        return SendResult("sent", "resend", provider_id=r.json().get("id"))
