"""Agents as the API shows them (the spec itself is app/schemas/agent_spec.py)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.agent_spec import AgentSpec
from app.schemas.common import Out

TemplateName = Literal["booking", "reminder", "support", "order", "custom"]


class AgentSummary(BaseModel):
    id: uuid.UUID
    name: str
    template: str
    status: str
    published_version: int | None
    draft_changed: bool
    number: str | None
    calls_7d: int
    booked_7d: int
    updated_at: datetime


class AgentOut(BaseModel):
    id: uuid.UUID
    name: str
    template: str
    status: str
    published_version: int | None
    draft: AgentSpec
    draft_changed: bool
    created_at: datetime
    updated_at: datetime


class AgentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    template: TemplateName = "booking"
    spec: AgentSpec | None = None


class AgentPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    status: Literal["live", "paused"] | None = None
    draft: AgentSpec | None = None


class PublishIn(BaseModel):
    note: str = Field(default="", max_length=240)


class AgentVersionOut(Out):
    id: uuid.UUID
    version: int
    note: str
    created_at: datetime
    published_by: uuid.UUID | None


class AgentVersionDetail(AgentVersionOut):
    spec: AgentSpec


class TemplateOut(BaseModel):
    template: str
    name: str
    description: str
    spec: AgentSpec
