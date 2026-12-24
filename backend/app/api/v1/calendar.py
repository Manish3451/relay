"""Calendar settings and availability. Bookings are in bookings.py, services and resources in their own files."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.api.deps import Ctx, Db, require_role
from app.calendar.provider import get_calendar
from app.calendar.schemas import CalendarSettingsIn, CalendarSettingsOut, Slots
from app.calendar.service import CalendarService
from app.core.config import get_settings
from app.core.errors import not_found
from app.db.models import Service

router = APIRouter(prefix="/v1/calendar", tags=["calendar"])


def _out(row) -> CalendarSettingsOut:
    return CalendarSettingsOut(
        time_zone=row.time_zone, business_hours=row.business_hours, calling_hours=row.calling_hours,
        slot_minutes=row.slot_minutes, buffer_minutes=row.buffer_minutes, horizon_days=row.horizon_days,
        min_notice_minutes=row.min_notice_minutes, holidays=row.holidays or [],
        provider=get_settings().calendar_provider)


@router.get("/settings", response_model=CalendarSettingsOut)
async def read_settings(ctx: Ctx, db: Db) -> CalendarSettingsOut:
    return _out(await CalendarService(db, ctx.org_id).settings())


@router.put("/settings", response_model=CalendarSettingsOut, dependencies=[require_role("admin")])
async def write_settings(body: CalendarSettingsIn, ctx: Ctx, db: Db) -> CalendarSettingsOut:
    row = await CalendarService(db, ctx.org_id).settings()
    data = body.model_dump(mode="json")
    for field, value in data.items():
        setattr(row, field, value)
    await db.flush()
    return _out(row)


@router.get("/availability", response_model=Slots)
async def availability(ctx: Ctx, db: Db, service_id: uuid.UUID,
                       day: Annotated[date | None, Query(alias="date")] = None,
                       days: Annotated[int, Query(ge=1, le=31)] = 1,
                       part_of_day: Literal["morning", "afternoon", "evening"] | None = None) -> Slots:
    service = await db.get(Service, service_id)
    if service is None:
        raise not_found("service")
    slots = await CalendarService(db, ctx.org_id, get_calendar()).availability(service, day, days, part_of_day)
    return Slots(slots=[s.__dict__ for s in slots])
