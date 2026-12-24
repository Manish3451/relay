"""Twilio SMS (SMS_PROVIDER=twilio). Paid per message: only on with TWILIO_ACCOUNT_SID + TWILIO_AUTH_TOKEN."""

from __future__ import annotations

import httpx

from app.messaging.port import Channel, SendResult


class TwilioSms:
    def __init__(self, account_sid: str, auth_token: str, from_number: str,
                 transport: httpx.AsyncBaseTransport | None = None):
        self.from_number = from_number
        self.url = f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json"
        self._client = httpx.AsyncClient(auth=(account_sid, auth_token), timeout=10.0, transport=transport)

    async def send(self, channel: Channel, to: str, body: str, subject: str = "") -> SendResult:
        try:
            r = await self._client.post(self.url, data={"To": to, "From": self.from_number, "Body": body})
        except httpx.HTTPError as exc:
            return SendResult("failed", "twilio", error=type(exc).__name__)
        if r.status_code >= 400:
            return SendResult("failed", "twilio", error=f"HTTP {r.status_code}: {r.text[:200]}")
        return SendResult("sent", "twilio", provider_id=r.json().get("sid"))
