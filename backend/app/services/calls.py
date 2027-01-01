"""Reading calls back: the list, and one call's full trace (what was said, what the agent did, how long each
stage took). Calls are written by the voice pipeline; this side only reads."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import not_found
from app.db.models import Booking, Call, Contact, Message
from app.repositories import calls as repo
from app.repositories.base import get_in_org, page
from app.schemas.calls import CallDetail, CallSummary, ContactActivity, MessageOut, ToolRunOut, TurnOut


async def list_calls(session: AsyncSession, org_id: uuid.UUID, limit: int, offset: int,
                     **filters) -> tuple[list[CallSummary], int]:
    rows, total = await page(session, repo.filtered(org_id, **filters), limit, offset)
    return [repo.to_summary(r) for r in rows], total


async def detail(session: AsyncSession, org_id: uuid.UUID, call_id: uuid.UUID) -> CallDetail:
    row = (await session.execute(repo.summary_query(org_id).where(Call.id == call_id))).first()
    if row is None:
        raise not_found("Call")
    base = repo.to_summary(row)
    return CallDetail(
        **base.model_dump(),
        turns=[TurnOut.model_validate(t) for t in await repo.turns(session, call_id)],
        tool_runs=[ToolRunOut.model_validate(t) for t in await repo.tool_runs(session, call_id)],
        messages=[MessageOut.model_validate(m) for m in await repo.messages(session, org_id, call_id=call_id)],
        booking_ids=await repo.booking_ids(session, call_id),
        extraction=await session.scalar(select(Call.extraction).where(Call.id == call_id)),
    )


async def contact_activity(session: AsyncSession, org_id: uuid.UUID, contact_id: uuid.UUID) -> ContactActivity:
    await get_in_org(session, Contact, org_id, contact_id, "Contact")
    calls = (await session.execute(repo.filtered(org_id, contact_id=contact_id).limit(50))).all()
    bookings = (await session.execute(repo.booking_query(org_id).where(Booking.contact_id == contact_id)
                                      .order_by(Booking.starts_at.desc()).limit(50))).all()
    msgs = await repo.messages(session, org_id, contact_id=contact_id)
    return ContactActivity(calls=[repo.to_summary(r) for r in calls], bookings=[repo.to_booking(b) for b in bookings],
                           messages=[MessageOut.model_validate(m) for m in msgs])


async def list_messages(session: AsyncSession, org_id: uuid.UUID, limit: int,
                        offset: int) -> tuple[list[MessageOut], int]:
    rows, total = await page(session, select(Message).where(Message.org_id == org_id)
                             .order_by(Message.created_at.desc()), limit, offset)
    return [MessageOut.model_validate(m) for m in rows], total
