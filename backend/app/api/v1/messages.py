"""Texts and emails the agents sent (or "logged, not sent" when no SMS/email provider is configured)."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import Ctx, Db, Limit, Offset
from app.schemas.calls import MessageOut
from app.schemas.common import Page
from app.services import calls as service

router = APIRouter(prefix="/v1/messages", tags=["messages"])


@router.get("", response_model=Page[MessageOut])
async def list_messages(ctx: Ctx, db: Db, limit: Limit = 50, offset: Offset = 0) -> dict:
    items, total = await service.list_messages(db, ctx.org_id, limit, offset)
    return {"items": items, "total": total}
