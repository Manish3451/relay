"""Knowledge base documents and search."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import Out


class KbDocumentOut(Out):
    id: uuid.UUID
    agent_id: uuid.UUID | None
    title: str
    source: str
    status: str
    chunk_count: int
    created_at: datetime
    updated_at: datetime


class KbDocumentDetail(KbDocumentOut):
    content: str


class KbCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=200_000)
    agent_id: uuid.UUID | None = None
    source: str = Field(default="text", max_length=400)


class KbPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    content: str | None = Field(default=None, min_length=1, max_length=200_000)


class KbSearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    agent_id: uuid.UUID | None = None
    k: int = Field(default=4, ge=1, le=20)


class KbHitOut(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    title: str
    text: str
    score: float


class KbSearchOut(BaseModel):
    hits: list[KbHitOut]
