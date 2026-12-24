"""The settings a new org starts with: weekdays 9 to 5, outbound calls 9 am to 8 pm Monday to Saturday."""

from __future__ import annotations

from typing import Any

WEEKDAYS_9_TO_5: dict[str, Any] = {d: [["09:00", "17:00"]] for d in ("mon", "tue", "wed", "thu", "fri")} | {
    "sat": [], "sun": []}
CALLING_HOURS: dict[str, Any] = {"start": "09:00", "end": "20:00", "days": ["mon", "tue", "wed", "thu", "fri", "sat"]}


def default_settings(time_zone: str) -> dict[str, Any]:
    return {
        "time_zone": time_zone,
        "business_hours": WEEKDAYS_9_TO_5,
        "calling_hours": CALLING_HOURS,
        "slot_minutes": 30,
        "buffer_minutes": 0,
        "horizon_days": 30,
        "min_notice_minutes": 60,
        "holidays": [],
    }
