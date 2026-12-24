"""Small helpers every repository uses. Each query also filters on org_id in code, on top of RLS:
two independent locks on the same door, so one mistake does not open it."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import not_found


async def get_in_org[M](session: AsyncSession, model: type[M], org_id: uuid.UUID, row_id: uuid.UUID, what: str) -> M:
    row = await session.scalar(select(model).where(model.id == row_id, model.org_id == org_id))  # type: ignore[attr-defined]
    if row is None:
        raise not_found(what)
    return row


async def page(session: AsyncSession, query: Select[Any], limit: int, offset: int) -> tuple[list[Any], int]:
    """One page of a query plus the total count (for "1-50 of 123")."""
    total = await session.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
    rows = (await session.execute(query.limit(limit).offset(offset))).all()
    return [r[0] if len(r) == 1 else r for r in rows], int(total)
