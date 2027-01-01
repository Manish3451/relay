"""Calls, their turns and tool runs (the trace), messages, and the short booking view used in histories."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.schemas.common import Out


class CallSummary(BaseModel):
    id: uuid.UUID
    number: int
    agent_id: uuid.UUID | None
    agent_name: str | None
    agent_version: int | None  # None = a test call on the draft
    direction: str
    channel: str
    from_number: str
    to_number: str
    contact_id: uuid.UUID | None
    contact_name: str | None
    status: str
    state: str
    outcome: str | None
    summary: str
    is_test: bool
    started_at: datetime
    ended_at: datetime | None
    duration_ms: int | None
    turn_count: int
    tool_count: int
    p95_first_audio_ms: int | None


class TurnOut(Out):
    idx: int
    speaker: str
    text: str
    heard_text: str | None
    state: str
    at_ms: int
    vad_ms: int | None
    stt_ms: int | None
    llm_ms: int | None
    tool_ms: int | None
    tts_ms: int | None
    first_audio_ms: int | None
    interrupted: bool


class ToolRunOut(Out):
    id: uuid.UUID
    turn_idx: int | None
    tool: str
    state: str
    input: dict[str, Any]
    output: dict[str, Any]
    ok: bool
    error: str | None
    ms: int
    idempotency_key: str | None
    created_at: datetime


class MessageOut(Out):
    id: uuid.UUID
    channel: str
    to: str
    body: str
    status: str
    provider: str
    created_at: datetime


class CallDetail(CallSummary):
    turns: list[TurnOut]
    tool_runs: list[ToolRunOut]
    messages: list[MessageOut]
    booking_ids: list[uuid.UUID]
    extraction: dict[str, Any] | None = None  # the call → JSON; None = not extracted (yet, or no fields)


class BookingBrief(BaseModel):
    """Same fields as the bookings API's Booking (CONTRACTS.md), for contact histories."""

    id: uuid.UUID
    contact_id: uuid.UUID
    contact_name: str | None
    contact_phone: str | None
    resource_id: uuid.UUID
    resource_name: str | None
    service_id: uuid.UUID
    service_name: str | None
    call_id: uuid.UUID | None
    starts_at: datetime
    ends_at: datetime
    status: str
    sync_status: str
    notes: str
    created_at: datetime


class ContactActivity(BaseModel):
    calls: list[CallSummary]
    bookings: list[BookingBrief]
    messages: list[MessageOut]
