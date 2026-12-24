"""Who or what gets booked: a technician, a chair, a room."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import Ctx, Db, require_role
from app.calendar.schemas import ResourceIn, ResourceOut, ResourcePatch
from app.core.errors import AppError, not_found
from app.db.models import Booking, Resource

router = APIRouter(prefix="/v1/resources", tags=["calendar"])


async def _get(db, resource_id: uuid.UUID) -> Resource:
    row = await db.get(Resource, resource_id)
    if row is None:
        raise not_found("resource")
    return row


async def _save(db) -> None:
    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError as exc:
        raise AppError("conflict", "A resource with that name already exists.", status=409) from exc


@router.get("", response_model=list[ResourceOut])
async def list_resources(ctx: Ctx, db: Db) -> list[Resource]:
    return list(await db.scalars(select(Resource).order_by(Resource.name)))


@router.post("", response_model=ResourceOut, status_code=201, dependencies=[require_role("admin")])
async def create(body: ResourceIn, ctx: Ctx, db: Db) -> Resource:
    row = Resource(org_id=ctx.org_id, **body.model_dump())
    db.add(row)
    await _save(db)
    return row


@router.patch("/{resource_id}", response_model=ResourceOut, dependencies=[require_role("admin")])
async def update(resource_id: uuid.UUID, body: ResourcePatch, ctx: Ctx, db: Db) -> Resource:
    row = await _get(db, resource_id)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    await _save(db)
    return row


@router.delete("/{resource_id}", status_code=204, dependencies=[require_role("admin")])
async def delete(resource_id: uuid.UUID, ctx: Ctx, db: Db) -> Response:
    row = await _get(db, resource_id)
    if await db.scalar(select(Booking.id).where(Booking.resource_id == row.id).limit(1)):
        row.active = False  # bookings point at it: keep the row, stop offering it
    else:
        await db.delete(row)
    return Response(status_code=204)
