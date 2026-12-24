"""API shapes for outbound calling: scheduled calls, attempts, rules, campaigns, compliance (docs/CONTRACTS.md)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.calendar.schemas import HHMM, check_zone


class ScheduledCallOut(BaseModel):
    id: uuid.UUID
    agent_id: uuid.UUID
    agent_name: str
    contact_id: uuid.UUID
    contact_name: str
    contact_phone: str
    contact_time_zone: str | None
    due_at: datetime
    source: str
    source_id: uuid.UUID | None
    purpose: str
    status: str
    attempts: int
    max_attempts: int
    last_reason: str | None
    created_at: datetime


class ScheduledCallCreate(BaseModel):
    agent_id: uuid.UUID
    contact_id: uuid.UUID
    due_at: datetime
    purpose: str = Field(default="", max_length=1000)
    max_attempts: int = Field(default=3, ge=1, le=10)
    next_allowed: bool = Field(default=False, description="Outside calling hours: move to the next allowed time")

    @field_validator("due_at")
    @classmethod
    def _aware(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("due_at needs a time zone offset")
        return v


class ScheduledCallPatch(BaseModel):
    due_at: datetime | None = None
    status: Literal["cancelled"] | None = None


class AttemptOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    attempt_no: int
    result: str
    reason: str | None
    call_id: uuid.UUID | None
    started_at: datetime
    ended_at: datetime | None


class CampaignAttemptOut(AttemptOut):
    contact_name: str
    contact_phone: str
    scheduled_call_id: uuid.UUID


class OutboundNow(BaseModel):
    agent_id: uuid.UUID
    contact_id: uuid.UUID
    purpose: str = Field(default="", max_length=1000)


class Audience(BaseModel):
    kind: Literal["tomorrow_bookings", "contacts"]
    contact_ids: list[uuid.UUID] = Field(default_factory=list)


class CallRuleIn(BaseModel):
    agent_id: uuid.UUID
    name: str = Field(min_length=1, max_length=120)
    rrule: str = Field(min_length=5, max_length=400)
    time_zone: str = "UTC"
    purpose: str = Field(default="", max_length=1000)
    audience: Audience
    active: bool = True

    _zone = field_validator("time_zone")(check_zone)


class CallRulePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    rrule: str | None = Field(default=None, min_length=5, max_length=400)
    time_zone: str | None = None
    purpose: str | None = Field(default=None, max_length=1000)
    audience: Audience | None = None
    active: bool | None = None

    @field_validator("time_zone")
    @classmethod
    def _zone(cls, v: str | None) -> str | None:
        return check_zone(v) if v else v


class CallRuleOut(BaseModel):
    id: uuid.UUID
    agent_id: uuid.UUID
    agent_name: str
    name: str
    rrule: str
    time_zone: str
    purpose: str
    audience: dict[str, Any]
    active: bool
    next_run_at: datetime | None
    last_run_at: datetime | None
    created_at: datetime


class Window(BaseModel):
    days: list[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]] = Field(min_length=1)
    start: str = Field(pattern=HHMM.pattern)
    end: str = Field(pattern=HHMM.pattern)

    @field_validator("end")
    @classmethod
    def _after(cls, v: str, info) -> str:
        if info.data.get("start") and v <= info.data["start"]:
            raise ValueError("end must be after start")
        return v


class CampaignIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    agent_id: uuid.UUID
    purpose: str = Field(default="", max_length=2000)
    window: Window
    max_attempts: int = Field(default=3, ge=1, le=10)
    backoff_minutes: list[int] = Field(default_factory=lambda: [15, 60, 1440], min_length=1, max_length=10)
    starts_on: date | None = None
    ends_on: date | None = None
    contact_ids: list[uuid.UUID] = Field(default_factory=list)
    tag: str | None = None


class CampaignPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    agent_id: uuid.UUID | None = None
    purpose: str | None = Field(default=None, max_length=2000)
    window: Window | None = None
    max_attempts: int | None = Field(default=None, ge=1, le=10)
    backoff_minutes: list[int] | None = Field(default=None, min_length=1, max_length=10)
    starts_on: date | None = None
    ends_on: date | None = None


class CampaignContactsIn(BaseModel):
    contact_ids: list[uuid.UUID] = Field(default_factory=list)
    tag: str | None = None


class CampaignOut(BaseModel):
    id: uuid.UUID
    name: str
    agent_id: uuid.UUID
    agent_name: str
    purpose: str
    status: str
    window: dict[str, Any]
    max_attempts: int
    backoff_minutes: list[int]
    starts_on: date | None
    ends_on: date | None
    created_at: datetime
    updated_at: datetime


class CampaignSummary(CampaignOut):
    counts: dict[str, int]
    answer_rate: float | None


class ComplianceOut(BaseModel):
    allowed: bool
    reasons: list[str]
    next_allowed_at: datetime | None
