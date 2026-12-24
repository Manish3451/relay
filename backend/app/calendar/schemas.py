"""API shapes for the calendar: settings, services, resources, slots, bookings (docs/CONTRACTS.md)."""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.calendar.hours import DAY_KEYS

HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def check_zone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"unknown time zone {value!r}") from exc
    return value


def check_hours(value: dict[str, Any]) -> dict[str, Any]:
    """{"mon": [["09:00", "17:00"]], ...}: every day key known, every window HH:MM to a later HH:MM."""
    out: dict[str, list[list[str]]] = {d: [] for d in DAY_KEYS}
    for day, windows in value.items():
        if day not in DAY_KEYS:
            raise ValueError(f"unknown day {day!r}")
        for window in windows or []:
            if len(window) != 2 or not all(HHMM.match(t) for t in window) or window[1] <= window[0]:
                raise ValueError(f"{day}: each window is [start, end] in HH:MM with end after start")
            out[day].append([window[0], window[1]])
    return out


class CallingHours(BaseModel):
    start: str = Field(pattern=HHMM.pattern)
    end: str = Field(pattern=HHMM.pattern)
    days: list[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]]


class CalendarSettingsIn(BaseModel):
    time_zone: str
    business_hours: dict[str, Any]
    calling_hours: CallingHours
    slot_minutes: int = Field(ge=5, le=240)
    buffer_minutes: int = Field(ge=0, le=240)
    horizon_days: int = Field(ge=1, le=365)
    min_notice_minutes: int = Field(ge=0, le=60 * 24 * 14)
    holidays: list[date] = Field(default_factory=list)

    _zone = field_validator("time_zone")(check_zone)
    _hours = field_validator("business_hours")(check_hours)


class CalendarSettingsOut(CalendarSettingsIn):
    provider: Literal["builtin", "google", "calcom"]


class ServiceIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    duration_minutes: int = Field(ge=5, le=24 * 60)
    buffer_minutes: int | None = Field(default=None, ge=0, le=240)
    active: bool = True


class ServicePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    duration_minutes: int | None = Field(default=None, ge=5, le=24 * 60)
    buffer_minutes: int | None = Field(default=None, ge=0, le=240)
    active: bool | None = None


class ServiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    duration_minutes: int
    buffer_minutes: int | None
    active: bool


class ResourceIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: str = Field(default="person", max_length=32)
    service_ids: list[uuid.UUID] = Field(default_factory=list)
    working_hours: dict[str, Any] | None = None
    active: bool = True

    @field_validator("working_hours")
    @classmethod
    def _hours(cls, v: dict[str, Any] | None) -> dict[str, Any] | None:
        return check_hours(v) if v is not None else None


class ResourcePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    kind: str | None = Field(default=None, max_length=32)
    service_ids: list[uuid.UUID] | None = None
    working_hours: dict[str, Any] | None = None
    active: bool | None = None

    @field_validator("working_hours")
    @classmethod
    def _hours(cls, v: dict[str, Any] | None) -> dict[str, Any] | None:
        return check_hours(v) if v is not None else None


class ResourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    kind: str
    service_ids: list[uuid.UUID]
    working_hours: dict[str, Any] | None
    active: bool


class SlotOut(BaseModel):
    slot_id: str
    resource_id: uuid.UUID
    resource_name: str
    service_id: uuid.UUID
    starts_at: datetime
    ends_at: datetime
    label: str


class Slots(BaseModel):
    slots: list[SlotOut]


class BookingOut(BaseModel):
    id: uuid.UUID
    contact_id: uuid.UUID
    contact_name: str
    contact_phone: str
    resource_id: uuid.UUID
    resource_name: str
    service_id: uuid.UUID
    service_name: str
    call_id: uuid.UUID | None
    starts_at: datetime
    ends_at: datetime
    status: str
    sync_status: str
    notes: str
    created_at: datetime


class BookingCreate(BaseModel):
    slot_id: str
    contact_id: uuid.UUID
    notes: str = Field(default="", max_length=2000)


class BookingPatch(BaseModel):
    """One change at a time: cancel, move to a new slot, or edit the notes."""

    status: Literal["cancelled"] | None = None
    slot_id: str | None = None
    notes: str | None = Field(default=None, max_length=2000)
