"""The signed-in user and their orgs. Works before the user has any org (the onboarding page needs it)."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import CurrentUser
from app.schemas.orgs import MembershipOut, MeOut, OrgOut, UserOut
from app.services import orgs as org_service

router = APIRouter(prefix="/v1", tags=["me"])


@router.get("/me", response_model=MeOut)
async def me(user: CurrentUser) -> MeOut:
    await org_service.accept_invites(user)
    row = await org_service.user_row(user.id)
    name = (row.name if row else "") or user.name
    memberships = [MembershipOut(org=OrgOut.model_validate(o), role=r)
                   for o, r in await org_service.memberships_of(user.id)]
    return MeOut(user=UserOut(id=user.id, email=user.email, name=name), memberships=memberships)
