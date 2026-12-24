"""The free dialer: an outbound call rings in the dashboard instead of on a real phone.

Nothing is sent anywhere. The attempt row itself is the "ring": the Live calls page lists attempts with
result=ringing (GET /v1/calls/ringing) and the person at the screen answers or declines. The scheduler tick turns
rings nobody answered into no_answer. Because the state is in Postgres, the cron container and the web container
need no shared memory.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from app.telephony.dialer import DialRequest, DialStart


class BrowserDialer:
    name = "browser"

    def __init__(self, ring_timeout_s: int):
        self.ring_timeout = timedelta(seconds=ring_timeout_s)

    async def dial(self, request: DialRequest, now: datetime) -> DialStart:
        return DialStart(result="ringing", ring_expires_at=now + self.ring_timeout)
