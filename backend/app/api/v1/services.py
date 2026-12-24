"""Services the business offers (name, length, buffer): what callers book."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import Ctx, Db, require_role
from app.calendar.schemas import ServiceIn, ServiceOut, ServicePatch
from app.core.errors import AppError, not_found
from app.db.models import Booking, Service

router = APIRouter(prefix="/v1/services", tags=["calendar"])


async def _get(db, service_id: uuid.UUID) -> Service:
    row = await db.get(Service, service_id)
    if row is None:
        raise not_found("service")
    return row


async def _save(db) -> None:
    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError as exc:
        raise AppError("conflict", "A service with that name already exists.", status=409) from exc


@router.get("", response_model=list[ServiceOut])
async def list_services(ctx: Ctx, db: Db) -> list[Service]:
    return list(await db.scalars(select(Service).order_by(Service.name)))


@router.post("", response_model=ServiceOut, status_code=201, dependencies=[require_role("admin")])
async def create(body: ServiceIn, ctx: Ctx, db: Db) -> Service:
    row = Service(org_id=ctx.org_id, **body.model_dump())
    db.add(row)
    await _save(db)
    return row


@router.patch("/{service_id}", response_model=ServiceOut, dependencies=[require_role("admin")])
async def update(service_id: uuid.UUID, body: ServicePatch, ctx: Ctx, db: Db) -> Service:
    row = await _get(db, service_id)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    await _save(db)
    return row


@router.delete("/{service_id}", status_code=204, dependencies=[require_role("admin")])
async def delete(service_id: uuid.UUID, ctx: Ctx, db: Db) -> Response:
    row = await _get(db, service_id)
    if await db.scalar(select(Booking.id).where(Booking.service_id == row.id).limit(1)):
        row.active = False  # bookings point at it: keep the row, stop offering it
    else:
        await db.delete(row)
    return Response(status_code=204)
