"""Texts and emails behind one port. The default adapter sends nothing and says so.

    MessagingPort.send(channel, to, body) ─► SendResult(status, provider, provider_id, error)
        log      (default)  status "logged_not_sent": the message is saved and shown, never sent, costs nothing
        twilio   (SMS_PROVIDER=twilio + keys)    Twilio Messages API
        resend   (EMAIL_PROVIDER=resend + key)   Resend email API

The app saves every message as a `messages` row whatever the adapter did (messaging/service.py), so the call
detail page shows exactly what the caller was (or would have been) sent.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

Channel = Literal["sms", "email"]


@dataclass(frozen=True)
class SendResult:
    status: Literal["sent", "logged_not_sent", "failed"]
    provider: str
    provider_id: str | None = None
    error: str | None = None


class MessagingPort(Protocol):
    async def send(self, channel: Channel, to: str, body: str, subject: str = "") -> SendResult: ...


class LogMessenger:
    """No provider: keep the message, send nothing."""

    async def send(self, channel: Channel, to: str, body: str, subject: str = "") -> SendResult:
        return SendResult(status="logged_not_sent", provider="log")
