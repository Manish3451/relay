"""Create an org (the creator becomes its owner), read and rename the current one."""

from __future__ import annotations

from fastapi import APIRouter, status

from app.api.deps import Ctx, CurrentUser, Db, require_role
from app.db.models import Org
from app.schemas.orgs import OrgCreate, OrgOut, OrgPatch
from app.services import orgs as org_service

router = APIRouter(prefix="/v1/orgs", tags=["orgs"])


@router.post("", response_model=OrgOut, status_code=status.HTTP_201_CREATED)
async def create(body: OrgCreate, user: CurrentUser) -> Org:
    return await org_service.create_org(user, body.name, body.time_zone)


@router.get("/current", response_model=OrgOut)
async def current(ctx: Ctx, db: Db) -> Org:
    org = await db.get(Org, ctx.org_id)
    assert org is not None  # the context came from a membership of this org
    return org


@router.patch("/current", response_model=OrgOut, dependencies=[require_role("admin")])
async def patch(body: OrgPatch, ctx: Ctx, db: Db) -> Org:
    org = await db.get(Org, ctx.org_id)
    assert org is not None
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(org, field, value)
    await db.flush()
    return org
