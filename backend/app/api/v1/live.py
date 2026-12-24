"""The Live calls page: what is happening right now.

    GET /v1/live                  calls with status=live (from Postgres) + their last lines (from the live hub)
    GET /v1/live/stream (SSE)     every line, state change and tool result of this org's calls as they happen.
                                  EventSource cannot send headers: ?access_token=...&org_id=... instead.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select
from sse_starlette.sse import EventSourceResponse

from app.api.deps import Ctx, Db, query_context
from app.db.models import Call, Turn
from app.repositories import calls as repo
from app.schemas.calls import CallSummary
from app.voice.live import hub

router = APIRouter(prefix="/v1/live", tags=["live"])


class LiveLine(BaseModel):
    speaker: str
    text: str
    at_ms: int


class LiveCall(CallSummary):
    last_lines: list[LiveLine]
    last_first_audio_ms: int | None


class LiveList(BaseModel):
    items: list[LiveCall]


@router.get("", response_model=LiveList)
async def live_calls(ctx: Ctx, db: Db) -> LiveList:
    rows = (await db.execute(repo.summary_query(ctx.org_id).where(Call.status == "live")
                             .order_by(Call.started_at.desc()))).all()
    items = []
    for row in rows:
        summary = repo.to_summary(row)
        lines = hub.last_lines(summary.id)
        if not lines:  # the hub only knows lines said since this process started: fall back to Postgres
            turns = list(await db.scalars(select(Turn).where(Turn.call_id == summary.id)
                                          .order_by(Turn.idx.desc()).limit(6)))
            lines = [{"speaker": t.speaker, "text": t.text, "at_ms": t.at_ms} for t in reversed(turns)]
        last_audio = await db.scalar(select(Turn.first_audio_ms).where(
            Turn.call_id == summary.id, Turn.first_audio_ms.is_not(None)).order_by(Turn.idx.desc()).limit(1))
        items.append(LiveCall(**summary.model_dump(), last_lines=[LiveLine(**ln) for ln in lines],
                              last_first_audio_ms=last_audio))
    return LiveList(items=items)


@router.get("/stream")
async def stream(access_token: str | None = None, org_id: str | None = None) -> EventSourceResponse:
    ctx = await query_context(access_token, org_id)
    org = ctx.org_id

    async def events() -> AsyncIterator[dict[str, str]]:
        q = hub.subscribe(org)
        try:
            while True:
                ev = await q.get()
                yield {"event": ev.type, "data": json.dumps(ev.data, default=str)}
        finally:
            hub.unsubscribe(org, q)

    return EventSourceResponse(events(), ping=15)


