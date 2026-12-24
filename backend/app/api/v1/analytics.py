"""The analytics page's numbers."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import Ctx, Db
from app.schemas.analytics import Analytics
from app.services import analytics as service

router = APIRouter(prefix="/v1/analytics", tags=["analytics"])


@router.get("", response_model=Analytics)
async def analytics(ctx: Ctx, db: Db, start: Annotated[datetime | None, Query(alias="from")] = None,
                    end: Annotated[datetime | None, Query(alias="to")] = None,
                    agent_id: uuid.UUID | None = None) -> Analytics:
    return await service.compute(db, ctx.org_id, start, end, agent_id)
