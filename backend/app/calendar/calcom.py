"""Cal.com adapter (CALENDAR_PROVIDER=calcom + CALCOM_API_KEY + CALCOM_EVENT_TYPE_ID). Off without a key.

Cal.com API v2: existing bookings in the range are busy times; a Relay booking is copied as a Cal.com booking of
one event type (the event type decides the host and the length on their side).
"""

from __future__ import annotations

from datetime import datetime

import httpx

from app.calendar.port import BookingCopy, CalendarUnavailable, Interval

API = "https://api.cal.com/v2"
API_VERSION = "2024-08-13"


class CalcomCalendar:
    name = "calcom"

    def __init__(self, api_key: str, event_type_id: int, transport: httpx.AsyncBaseTransport | None = None):
        self.event_type_id = event_type_id
        self._client = httpx.AsyncClient(base_url=API, timeout=5.0, transport=transport, headers={
            "Authorization": f"Bearer {api_key}", "cal-api-version": API_VERSION})

    async def _call(self, method: str, path: str, **kw) -> httpx.Response:
        try:
            r = await self._client.request(method, path, **kw)
            r.raise_for_status()
            return r
        except httpx.HTTPError as exc:
            raise CalendarUnavailable(f"cal.com: {type(exc).__name__}") from exc

    async def busy(self, start: datetime, end: datetime) -> list[Interval]:
        r = await self._call("GET", "/bookings", params={
            "afterStart": start.isoformat(), "beforeEnd": end.isoformat(), "status": "upcoming"})
        return [(datetime.fromisoformat(b["start"].replace("Z", "+00:00")),
                 datetime.fromisoformat(b["end"].replace("Z", "+00:00"))) for b in r.json().get("data", [])]

    async def push(self, booking: BookingCopy) -> str | None:
        r = await self._call("POST", "/bookings", json={
            "eventTypeId": self.event_type_id,
            "start": booking.starts_at.isoformat(),
            "attendee": {"name": booking.title, "timeZone": "UTC", "email": "no-reply@relay.local"},
            "metadata": {"source": "relay", "note": booking.description[:400]},
        })
        return str(r.json()["data"]["uid"])

    async def remove(self, external_ref: str) -> None:
        await self._call("POST", f"/bookings/{external_ref}/cancel", json={"cancellationReason": "cancelled in Relay"})
