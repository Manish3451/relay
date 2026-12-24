"""Orgs, the signed-in user, and the team."""

from __future__ import annotations

import uuid
from datetime import datetime
from zoneinfo import available_timezones

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas.common import Out


def check_time_zone(value: str) -> str:
    if value not in available_timezones():
        raise ValueError(f"unknown time zone {value!r} (use an IANA name like America/New_York)")
    return value


class OrgOut(Out):
    id: uuid.UUID
    name: str
    slug: str
    time_zone: str
    created_at: datetime


class OrgCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    time_zone: str = "UTC"

    @field_validator("time_zone")
    @classmethod
    def _zone(cls, v: str) -> str:
        return check_time_zone(v)


class OrgPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    time_zone: str | None = None

    @field_validator("time_zone")
    @classmethod
    def _zone(cls, v: str | None) -> str | None:
        return check_time_zone(v) if v is not None else None


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    name: str


class MembershipOut(BaseModel):
    org: OrgOut
    role: str


class MeOut(BaseModel):
    user: UserOut
    memberships: list[MembershipOut]


class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    name: str
    role: str
    created_at: datetime


class InviteOut(Out):
    id: uuid.UUID
    email: str
    role: str
    created_at: datetime


class TeamOut(BaseModel):
    members: list[MemberOut]
    invites: list[InviteOut]


class InviteCreate(BaseModel):
    email: EmailStr
    role: str = Field(pattern="^(admin|member|viewer)$")


class RolePatch(BaseModel):
    role: str = Field(pattern="^(owner|admin|member|viewer)$")
