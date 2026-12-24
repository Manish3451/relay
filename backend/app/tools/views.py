"""How rows are shown to the agent: short, speakable, no internal fields it could misuse."""

from __future__ import annotations

from typing import Any
from zoneinfo import ZoneInfo

from app.calendar.hours import spoken_label
from app.db.models import Booking, Contact


def contact_view(c: Contact) -> dict[str, Any]:
    return {"contact_id": str(c.id), "name": c.name, "phone": c.phone_e164, "email": c.email,
            "time_zone": c.time_zone}


def booking_view(b: Booking, tz: ZoneInfo, service: str = "", resource: str = "") -> dict[str, Any]:
    return {"booking_id": str(b.id), "service": service, "with": resource, "starts_at": b.starts_at.isoformat(),
            "label": spoken_label(b.starts_at, tz), "status": b.status}
