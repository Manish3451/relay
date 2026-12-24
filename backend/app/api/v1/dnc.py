"""The do-not-call list. The scheduler's compliance guard reads it before every outbound dial."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Response
from sqlalchemy import select

from app.api.deps import Ctx, Db, require_role
from app.db.models import DncNumber
from app.schemas.common import Items
from app.schemas.directory import DncCreate, DncOut
from app.services import contacts as service

router = APIRouter(prefix="/v1/dnc", tags=["do-not-call"])


@router.get("", response_model=Items[DncOut])
async def list_dnc(ctx: Ctx, db: Db) -> dict:
    rows = await db.scalars(select(DncNumber).where(DncNumber.org_id == ctx.org_id)
                            .order_by(DncNumber.created_at.desc()))
    return {"items": list(rows.all())}


@router.post("", response_model=DncOut, status_code=201, dependencies=[require_role("member")])
async def add(body: DncCreate, ctx: Ctx, db: Db) -> DncNumber:
    return await service.add_dnc(db, ctx.org_id, ctx.user_id, body.phone, body.reason)


@router.delete("/{dnc_id}", status_code=204, dependencies=[require_role("member")])
async def remove(dnc_id: uuid.UUID, ctx: Ctx, db: Db) -> Response:
    await service.remove_dnc(db, ctx.org_id, dnc_id)
    return Response(status_code=204)
