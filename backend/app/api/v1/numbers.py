"""Phone numbers: free browser test lines, or a Twilio number the business owns (only with Twilio keys)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Response

from app.api.deps import Ctx, Db, require_role
from app.schemas.common import Items
from app.schemas.directory import NumberCreate, NumberPatch, PhoneNumberOut
from app.services import numbers as service

router = APIRouter(prefix="/v1/numbers", tags=["numbers"])


@router.get("", response_model=Items[PhoneNumberOut])
async def list_numbers(ctx: Ctx, db: Db) -> dict:
    return {"items": await service.list_numbers(db, ctx.org_id)}


@router.post("", response_model=PhoneNumberOut, status_code=201, dependencies=[require_role("admin")])
async def create(body: NumberCreate, ctx: Ctx, db: Db) -> PhoneNumberOut:
    return await service.create(db, ctx.org_id, body)


@router.patch("/{number_id}", response_model=PhoneNumberOut, dependencies=[require_role("admin")])
async def patch(number_id: uuid.UUID, body: NumberPatch, ctx: Ctx, db: Db) -> PhoneNumberOut:
    return await service.update(db, ctx.org_id, number_id, body)


@router.delete("/{number_id}", status_code=204, dependencies=[require_role("admin")])
async def delete(number_id: uuid.UUID, ctx: Ctx, db: Db) -> Response:
    await service.delete(db, ctx.org_id, number_id)
    return Response(status_code=204)
