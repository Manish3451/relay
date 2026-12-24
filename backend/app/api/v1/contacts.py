"""Contacts (the built-in CRM)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Response

from app.api.deps import Ctx, Db, Limit, Offset, require_role
from app.schemas.calls import ContactActivity
from app.schemas.common import Page
from app.schemas.directory import ContactCreate, ContactImport, ContactOut, ContactPatch, ImportResult
from app.services import calls as call_service
from app.services import contacts as service

router = APIRouter(prefix="/v1/contacts", tags=["contacts"])


@router.get("", response_model=Page[ContactOut])
async def list_contacts(ctx: Ctx, db: Db, q: str | None = None, tag: str | None = None,
                        limit: Limit = 50, offset: Offset = 0) -> dict:
    items, total = await service.list_contacts(db, ctx.org_id, q, tag, limit, offset)
    return {"items": items, "total": total}


@router.post("", response_model=ContactOut, status_code=201, dependencies=[require_role("member")])
async def create(body: ContactCreate, ctx: Ctx, db: Db) -> ContactOut:
    return await service.create(db, ctx.org_id, body)


@router.post("/import", response_model=ImportResult, dependencies=[require_role("member")])
async def import_csv(body: ContactImport, ctx: Ctx, db: Db) -> ImportResult:
    return await service.import_csv(db, ctx.org_id, body.csv)


@router.get("/{contact_id}", response_model=ContactOut)
async def get(contact_id: uuid.UUID, ctx: Ctx, db: Db) -> ContactOut:
    return await service.get_out(db, ctx.org_id, contact_id)


@router.patch("/{contact_id}", response_model=ContactOut, dependencies=[require_role("member")])
async def patch(contact_id: uuid.UUID, body: ContactPatch, ctx: Ctx, db: Db) -> ContactOut:
    return await service.update(db, ctx.org_id, contact_id, body)


@router.delete("/{contact_id}", status_code=204, dependencies=[require_role("member")])
async def delete(contact_id: uuid.UUID, ctx: Ctx, db: Db) -> Response:
    await service.delete_contact(db, ctx.org_id, contact_id)
    return Response(status_code=204)


@router.get("/{contact_id}/activity", response_model=ContactActivity)
async def activity(contact_id: uuid.UUID, ctx: Ctx, db: Db) -> ContactActivity:
    return await call_service.contact_activity(db, ctx.org_id, contact_id)
