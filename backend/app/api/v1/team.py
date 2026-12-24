"""The team page: members, invites, roles."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Response, status

from app.api.deps import Ctx, Db, require_role
from app.db.models import Invite
from app.schemas.orgs import InviteCreate, InviteOut, MemberOut, RolePatch, TeamOut
from app.services import team as team_service

router = APIRouter(prefix="/v1/team", tags=["team"])


@router.get("", response_model=TeamOut)
async def team(ctx: Ctx, db: Db) -> TeamOut:
    members = [MemberOut(user_id=u.id, email=u.email, name=u.name, role=m.role, created_at=m.created_at)
               for m, u in await team_service.members(db, ctx.org_id)]
    invites = [InviteOut.model_validate(i) for i in await team_service.pending_invites(db, ctx.org_id)]
    return TeamOut(members=members, invites=invites)


@router.post("/invites", response_model=InviteOut, status_code=201, dependencies=[require_role("admin")])
async def invite(body: InviteCreate, ctx: Ctx, db: Db) -> Invite:
    return await team_service.invite(db, ctx, body.email, body.role)


@router.delete("/invites/{invite_id}", status_code=204, dependencies=[require_role("admin")])
async def delete_invite(invite_id: uuid.UUID, ctx: Ctx, db: Db) -> Response:
    await team_service.delete_invite(db, ctx.org_id, invite_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/members/{user_id}", response_model=MemberOut, dependencies=[require_role("owner")])
async def set_role(user_id: uuid.UUID, body: RolePatch, ctx: Ctx, db: Db) -> MemberOut:
    m = await team_service.set_role(db, ctx, user_id, body.role)
    u = next(u for mm, u in await team_service.members(db, ctx.org_id) if mm.id == m.id)
    return MemberOut(user_id=u.id, email=u.email, name=u.name, role=m.role, created_at=m.created_at)


@router.delete("/members/{user_id}", status_code=204, dependencies=[require_role("admin")])
async def remove(user_id: uuid.UUID, ctx: Ctx, db: Db) -> Response:
    await team_service.remove(db, ctx, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
