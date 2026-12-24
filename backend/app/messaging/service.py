"""Send a text or an email and keep a record of it, whichever adapter is on.

    send_message(...) ─► Messenger picks the adapter for the channel ─► SendResult ─► one `messages` row
"""

from __future__ import annotations

import uuid
from functools import lru_cache

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.models import Message
from app.messaging.port import Channel, LogMessenger, MessagingPort, SendResult


class Messenger:
    """SMS and email adapters side by side; each channel has its own provider setting."""

    def __init__(self, sms: MessagingPort, email: MessagingPort):
        self.sms = sms
        self.email = email

    async def send(self, channel: Channel, to: str, body: str, subject: str = "") -> SendResult:
        return await (self.sms if channel == "sms" else self.email).send(channel, to, body, subject)


def build_messenger(settings: Settings) -> Messenger:
    sms: MessagingPort = LogMessenger()
    email: MessagingPort = LogMessenger()
    if settings.sms_provider == "twilio":
        if not (settings.twilio_account_sid and settings.twilio_auth_token and settings.twilio_from_number):
            raise RuntimeError("SMS_PROVIDER=twilio needs TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER")
        from app.messaging.twilio_sms import TwilioSms

        sms = TwilioSms(settings.twilio_account_sid, settings.twilio_auth_token.get_secret_value(),
                        settings.twilio_from_number)
    if settings.email_provider == "resend":
        if not settings.resend_api_key:
            raise RuntimeError("EMAIL_PROVIDER=resend needs RESEND_API_KEY")
        from app.messaging.resend_email import ResendEmail

        email = ResendEmail(settings.resend_api_key.get_secret_value(), settings.email_from)
    return Messenger(sms, email)


@lru_cache
def get_messenger() -> Messenger:
    return build_messenger(get_settings())


async def send_message(session: AsyncSession, org_id: uuid.UUID, messenger: MessagingPort, channel: Channel, to: str,
                       body: str, *, subject: str = "", call_id: uuid.UUID | None = None,
                       booking_id: uuid.UUID | None = None, contact_id: uuid.UUID | None = None) -> Message:
    result = await messenger.send(channel, to, body, subject)
    row = Message(org_id=org_id, call_id=call_id, booking_id=booking_id, contact_id=contact_id, channel=channel,
                  to=to, body=body, status=result.status, provider=result.provider, provider_id=result.provider_id,
                  error=result.error)
    session.add(row)
    await session.flush()
    return row
