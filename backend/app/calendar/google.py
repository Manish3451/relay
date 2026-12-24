"""Google Calendar adapter (CALENDAR_PROVIDER=google + GOOGLE_CALENDAR_TOKEN). Off without a token.

Uses the Calendar v3 REST API directly: freeBusy for busy times, events.insert / events.delete for copies.
The token is an OAuth access token with the calendar scope; refreshing it is the integration's job.
"""

from __future__ import annotations

from datetime import datetime
from urllib.parse import quote

import httpx

from app.calendar.port import BookingCopy, CalendarUnavailable, Interval

API = "https://www.googleapis.com/calendar/v3"


class GoogleCalendar:
    name = "google"

    def __init__(self, token: str, calendar_id: str = "primary", transport: httpx.AsyncBaseTransport | None = None):
        self.calendar_id = calendar_id
        self._client = httpx.AsyncClient(base_url=API, timeout=5.0, transport=transport,
                                         headers={"Authorization": f"Bearer {token}"})

    async def _call(self, method: str, path: str, **kw) -> httpx.Response:
        try:
            r = await self._client.request(method, path, **kw)
            r.raise_for_status()
            return r
        except httpx.HTTPError as exc:
            raise CalendarUnavailable(f"google calendar: {type(exc).__name__}") from exc

    async def busy(self, start: datetime, end: datetime) -> list[Interval]:
        r = await self._call("POST", "/freeBusy", json={
            "timeMin": start.isoformat(), "timeMax": end.isoformat(), "items": [{"id": self.calendar_id}]})
        periods = r.json().get("calendars", {}).get(self.calendar_id, {}).get("busy", [])
        return [(datetime.fromisoformat(p["start"]), datetime.fromisoformat(p["end"])) for p in periods]

    async def push(self, booking: BookingCopy) -> str | None:
        r = await self._call("POST", f"/calendars/{quote(self.calendar_id)}/events", json={
            "summary": booking.title,
            "description": booking.description,
            "start": {"dateTime": booking.starts_at.isoformat()},
            "end": {"dateTime": booking.ends_at.isoformat()},
        })
        return r.json()["id"]

    async def remove(self, external_ref: str) -> None:
        await self._call("DELETE", f"/calendars/{quote(self.calendar_id)}/events/{quote(external_ref)}")
