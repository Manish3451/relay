"""Pick the calendar adapter named in CALENDAR_PROVIDER. A named provider without its key stops with a clear error
instead of quietly falling back to the built-in calendar (the business would think Google was in use)."""

from __future__ import annotations

from functools import lru_cache

from app.calendar.port import BuiltinCalendar, CalendarPort
from app.core.config import Settings, get_settings


def build_calendar(settings: Settings) -> CalendarPort:
    if settings.calendar_provider == "google":
        if not settings.google_calendar_token:
            raise RuntimeError("CALENDAR_PROVIDER=google needs GOOGLE_CALENDAR_TOKEN")
        from app.calendar.google import GoogleCalendar

        return GoogleCalendar(settings.google_calendar_token.get_secret_value(), settings.google_calendar_id)
    if settings.calendar_provider == "calcom":
        event_type = getattr(settings, "calcom_event_type_id", None)
        if not settings.calcom_api_key or not event_type:
            raise RuntimeError("CALENDAR_PROVIDER=calcom needs CALCOM_API_KEY and CALCOM_EVENT_TYPE_ID")
        from app.calendar.calcom import CalcomCalendar

        return CalcomCalendar(settings.calcom_api_key.get_secret_value(), int(event_type))
    return BuiltinCalendar()


@lru_cache
def get_calendar() -> CalendarPort:
    return build_calendar(get_settings())
