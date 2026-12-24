"""Call queries: one SELECT builds the list row (names, counts, p95 latency) so the calls page is one round trip."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Agent, Booking, Call, Contact, Message, Resource, Service, ToolRun, Turn
from app.schemas.calls import BookingBrief, CallSummary


def summary_query(org_id: uuid.UUID) -> Select[Any]:
    turns = (select(func.count()).where(Turn.call_id == Call.id).correlate(Call).scalar_subquery())
    tools = (select(func.count()).where(ToolRun.call_id == Call.id).correlate(Call).scalar_subquery())
    p95 = (select(func.percentile_cont(0.95).within_group(Turn.first_audio_ms))
           .where(Turn.call_id == Call.id, Turn.first_audio_ms.is_not(None)).correlate(Call).scalar_subquery())
    return (select(Call, Agent.name, Contact.name, turns.label("turns"), tools.label("tools"), p95.label("p95"))
            .outerjoin(Agent, Agent.id == Call.agent_id).outerjoin(Contact, Contact.id == Call.contact_id)
            .where(Call.org_id == org_id))


def to_summary(row: Any) -> CallSummary:
    c, agent_name, contact_name, turns, tools, p95 = row
    return CallSummary(id=c.id, number=c.number, agent_id=c.agent_id, agent_name=agent_name,
                       agent_version=c.agent_version, direction=c.direction,
                       channel=c.channel, from_number=c.from_number, to_number=c.to_number, contact_id=c.contact_id,
                       contact_name=contact_name, status=c.status, state=c.state, outcome=c.outcome,
                       summary=c.summary, is_test=c.is_test, started_at=c.started_at, ended_at=c.ended_at,
                       duration_ms=c.duration_ms, turn_count=int(turns or 0), tool_count=int(tools or 0),
                       p95_first_audio_ms=round(p95) if p95 is not None else None)


def filtered(org_id: uuid.UUID, *, direction: str | None = None, outcome: str | None = None,
             agent_id: uuid.UUID | None = None, q: str | None = None, start: datetime | None = None,
             end: datetime | None = None, contact_id: uuid.UUID | None = None) -> Select[Any]:
    query = summary_query(org_id).order_by(Call.started_at.desc())
    if direction:
        query = query.where(Call.direction == direction)
    if outcome:
        query = query.where(Call.outcome == outcome)
    if agent_id:
        query = query.where(Call.agent_id == agent_id)
    if contact_id:
        query = query.where(Call.contact_id == contact_id)
    if start:
        query = query.where(Call.started_at >= start)
    if end:
        query = query.where(Call.started_at < end)
    if q:
        like = f"%{q.strip()}%"
        conds = [Contact.name.ilike(like), Call.summary.ilike(like), Call.from_number.contains(q.strip()),
                 Call.to_number.contains(q.strip())]
        if q.strip().isdigit():
            conds.append(Call.number == int(q.strip()))
        query = query.where(or_(*conds))
    return query


def booking_query(org_id: uuid.UUID) -> Select[Any]:
    return (select(Booking, Contact.name, Contact.phone_e164, Resource.name, Service.name)
            .outerjoin(Contact, Contact.id == Booking.contact_id)
            .outerjoin(Resource, Resource.id == Booking.resource_id)
            .outerjoin(Service, Service.id == Booking.service_id).where(Booking.org_id == org_id))


def to_booking(row: Any) -> BookingBrief:
    b, cname, cphone, rname, sname = row
    return BookingBrief(id=b.id, contact_id=b.contact_id, contact_name=cname, contact_phone=cphone,
                        resource_id=b.resource_id, resource_name=rname, service_id=b.service_id, service_name=sname,
                        call_id=b.call_id, starts_at=b.starts_at, ends_at=b.ends_at, status=b.status,
                        sync_status=b.sync_status, notes=b.notes, created_at=b.created_at)


async def turns(session: AsyncSession, call_id: uuid.UUID) -> list[Turn]:
    return list((await session.scalars(select(Turn).where(Turn.call_id == call_id).order_by(Turn.idx))).all())


async def tool_runs(session: AsyncSession, call_id: uuid.UUID) -> list[ToolRun]:
    return list((await session.scalars(select(ToolRun).where(ToolRun.call_id == call_id)
                                       .order_by(ToolRun.created_at))).all())


async def messages(session: AsyncSession, org_id: uuid.UUID, *, call_id: uuid.UUID | None = None,
                   contact_id: uuid.UUID | None = None) -> list[Message]:
    q = select(Message).where(Message.org_id == org_id).order_by(Message.created_at)
    if call_id:
        q = q.where(Message.call_id == call_id)
    if contact_id:
        q = q.where(Message.contact_id == contact_id)
    return list((await session.scalars(q)).all())


async def booking_ids(session: AsyncSession, call_id: uuid.UUID) -> list[uuid.UUID]:
    return list((await session.scalars(select(Booking.id).where(Booking.call_id == call_id)
                                       .order_by(Booking.created_at))).all())
