"""Phone numbers, contacts and the do-not-call list."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas.common import Out
from app.schemas.orgs import check_time_zone


class PhoneNumberOut(BaseModel):
    id: uuid.UUID
    e164: str
    label: str
    provider: str
    agent_id: uuid.UUID | None
    agent_name: str | None
    status: str
    created_at: datetime


class NumberCreate(BaseModel):
    provider: Literal["browser", "twilio"] = "browser"
    label: str = Field(default="", max_length=120)
    agent_id: uuid.UUID | None = None
    e164: str | None = None  # twilio only: a number the business already owns in its Twilio account


class NumberPatch(BaseModel):
    label: str | None = Field(default=None, max_length=120)
    agent_id: uuid.UUID | None = None
    status: Literal["active", "released"] | None = None


class ContactOut(BaseModel):
    id: uuid.UUID
    name: str
    phone_e164: str
    email: str | None
    time_zone: str | None
    consent_outbound: bool
    tags: list[str]
    notes: str
    dnc: bool
    last_called_at: datetime | None
    created_at: datetime
    updated_at: datetime


class _ContactFields(BaseModel):
    email: EmailStr | None = None
    time_zone: str | None = None
    consent_outbound: bool | None = None
    tags: list[str] | None = None
    notes: str | None = Field(default=None, max_length=4000)

    @field_validator("time_zone")
    @classmethod
    def _zone(cls, v: str | None) -> str | None:
        return check_time_zone(v) if v else None

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str] | None) -> list[str] | None:
        return sorted({t.strip().lower()[:40] for t in v if t.strip()}) if v is not None else None


class ContactCreate(_ContactFields):
    name: str = Field(default="", max_length=120)
    phone: str = Field(min_length=3, max_length=40)


class ContactPatch(_ContactFields):
    name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, min_length=3, max_length=40)


class ContactImport(BaseModel):
    csv: str = Field(max_length=2_000_000)


class ImportSkip(BaseModel):
    row: int
    reason: str


class ImportResult(BaseModel):
    created: int
    updated: int
    skipped: list[ImportSkip]


class DncOut(Out):
    id: uuid.UUID
    phone_e164: str
    reason: str
    created_at: datetime


class DncCreate(BaseModel):
    phone: str = Field(min_length=3, max_length=40)
    reason: str = Field(default="", max_length=240)
