"""Bookings for the dashboard and the public API. The same CalendarService as the agent's tools, so a booking made
here is checked by exactly the same rules (and the same Postgres constraint) as one made on a call."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Header, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Ctx, Db, require_role
from app.calendar.provider import get_calendar
from app.calendar.schemas import BookingCreate, BookingOut, BookingPatch
from app.calendar.service import CalendarService, push_booking
from app.core.errors import AppError
from app.db.models import Booking, Contact, Resource, Service
from app.schemas.common import Page

router = APIRouter(prefix="/v1/bookings", tags=["bookings"])


def _query():
    return (select(Booking, Contact.name, Contact.phone_e164, Resource.name, Service.name)
            .join(Contact, Contact.id == Booking.contact_id)
            .join(Resource, Resource.id == Booking.resource_id)
            .join(Service, Service.id == Booking.service_id))


def _out(row) -> BookingOut:
    b, contact_name, phone, resource_name, service_name = row
    return BookingOut(id=b.id, contact_id=b.contact_id, contact_name=contact_name, contact_phone=phone,
                      resource_id=b.resource_id, resource_name=resource_name, service_id=b.service_id,
                      service_name=service_name, call_id=b.call_id, starts_at=b.starts_at, ends_at=b.ends_at,
                      status=b.status, sync_status=b.sync_status, notes=b.notes, created_at=b.created_at)


async def _one(db: AsyncSession, booking_id: uuid.UUID) -> BookingOut:
    row = (await db.execute(_query().where(Booking.id == booking_id))).one()
    return _out(row)


@router.get("", response_model=Page[BookingOut])
async def list_bookings(ctx: Ctx, db: Db, start: Annotated[datetime | None, Query(alias="from")] = None,
                        end: Annotated[datetime | None, Query(alias="to")] = None, status: str | None = None,
                        resource_id: uuid.UUID | None = None, contact_id: uuid.UUID | None = None,
                        limit: Annotated[int, Query(ge=1, le=500)] = 100,
                        offset: Annotated[int, Query(ge=0)] = 0) -> Page[BookingOut]:
    filters = [Booking.org_id == ctx.org_id]
    if start:
        filters.append(Booking.ends_at > start)
    if end:
        filters.append(Booking.starts_at < end)
    if status:
        filters.append(Booking.status == status)
    if resource_id:
        filters.append(Booking.resource_id == resource_id)
    if contact_id:
        filters.append(Booking.contact_id == contact_id)
    total = await db.scalar(select(func.count()).select_from(Booking).where(*filters))
    rows = await db.execute(_query().where(*filters).order_by(Booking.starts_at).limit(limit).offset(offset))
    return Page(items=[_out(r) for r in rows], total=total or 0)


@router.post("", response_model=BookingOut, status_code=201, dependencies=[require_role("member")])
async def create(body: BookingCreate, ctx: Ctx, db: Db, tasks: BackgroundTasks,
                 idempotency_key: Annotated[str | None, Header(max_length=64)] = None) -> BookingOut:
    """Idempotency-Key header: send the same key again (a retry) and you get the first booking back."""
    port = get_calendar()
    result = await CalendarService(db, ctx.org_id, port).book(
        body.slot_id, body.contact_id, idempotency_key or uuid.uuid4().hex, notes=body.notes)
    if result.created and port.name != "builtin":
        tasks.add_task(push_booking, ctx.org_id, result.booking.id, port)
    return await _one(db, result.booking.id)


@router.patch("/{booking_id}", response_model=BookingOut, dependencies=[require_role("member")])
async def update(booking_id: uuid.UUID, body: BookingPatch, ctx: Ctx, db: Db, tasks: BackgroundTasks) -> BookingOut:
    changes = sum(x is not None for x in (body.status, body.slot_id, body.notes))
    if changes != 1:
        raise AppError("invalid", "Send exactly one of status, slot_id or notes.", status=422)
    port = get_calendar()
    cal = CalendarService(db, ctx.org_id, port)
    target = booking_id
    if body.status == "cancelled":
        await cal.cancel(booking_id)
    elif body.slot_id:
        key = hashlib.sha256(f"move|{booking_id}|{body.slot_id}".encode()).hexdigest()
        result = await cal.reschedule(booking_id, body.slot_id, key)
        target = result.booking.id
        if result.created and port.name != "builtin":
            tasks.add_task(push_booking, ctx.org_id, target, port)
    else:
        booking = await cal.get_booking(booking_id)
        booking.notes = body.notes or ""
    await db.flush()
    return await _one(db, target)
