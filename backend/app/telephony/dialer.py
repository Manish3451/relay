"""The dialer port: how the scheduler places an outbound call, whatever the phone network is.

    scheduler ──► Dialer.dial(DialRequest) ──► DialStart(result="ringing" | "failed", ...)
                     BrowserDialer (default, free)  the call "rings" in the dashboard (Live calls: the pretend phone);
                                                     answer → a normal browser call; nobody answers in RING_TIMEOUT_S
                                                     → no_answer, and the scheduler retries later
                     TwilioDialer (TELEPHONY_PROVIDER=twilio, paid)  app/telephony/twilio.py; Twilio's status
                                                     callback reports no-answer / busy / failed

Answered calls end through app/scheduler/outcomes.py, so both dialers share one retry and follow-up policy.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

from app.core.config import Settings


@dataclass(frozen=True)
class DialRequest:
    attempt_id: uuid.UUID
    scheduled_call_id: uuid.UUID
    org_id: uuid.UUID
    agent_id: uuid.UUID
    contact_id: uuid.UUID
    to_number: str  # E.164
    purpose: str


@dataclass(frozen=True)
class DialStart:
    result: Literal["ringing", "failed"]
    ring_expires_at: datetime | None = None
    provider_sid: str | None = None
    reason: str | None = None


class Dialer(Protocol):
    name: str

    async def dial(self, request: DialRequest, now: datetime) -> DialStart: ...


def build_dialer(settings: Settings) -> Dialer:
    if settings.telephony_provider == "twilio":
        from app.telephony.twilio import TwilioDialer  # the voice side owns Twilio; imported only when chosen

        return TwilioDialer(settings)
    from app.telephony.browser import BrowserDialer

    return BrowserDialer(settings.ring_timeout_s)
