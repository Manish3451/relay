"""Outbound calling for the API: list and create scheduled calls, rules and campaigns, with names joined in.
Routers stay thin; the rules (calling hours, windows, dedupe) live here and in the scheduler modules."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.calendar.hours import holiday_dates
from app.core.errors import AppError, not_found
from app.db.models import Agent, CalendarSettings, CallAttempt, CallRule, Campaign, Contact, ScheduledCall
from app.scheduler.compliance import contact_zone, next_allowed, time_reasons
from app.scheduler.rules import preview
from app.scheduler.schemas import CallRuleOut, CampaignOut, CampaignSummary, ScheduledCallOut

OPEN = ("scheduled", "retrying")


def scheduled_query() -> Select:
    return (select(ScheduledCall, Agent.name, Contact.name, Contact.phone_e164, Contact.time_zone)
            .join(Agent, Agent.id == ScheduledCall.agent_id).join(Contact, Contact.id == ScheduledCall.contact_id))


def scheduled_out(row: Any) -> ScheduledCallOut:
    sc, agent_name, contact_name, phone, tz = row
    return ScheduledCallOut(id=sc.id, agent_id=sc.agent_id, agent_name=agent_name, contact_id=sc.contact_id,
                            contact_name=contact_name, contact_phone=phone, contact_time_zone=tz, due_at=sc.due_at,
                            source=sc.source, source_id=sc.source_id, purpose=sc.purpose, status=sc.status,
                            attempts=sc.attempts, max_attempts=sc.max_attempts, last_reason=sc.last_reason,
                            created_at=sc.created_at)


async def scheduled_one(db: AsyncSession, sc_id: uuid.UUID) -> ScheduledCallOut:
    row = (await db.execute(scheduled_query().where(ScheduledCall.id == sc_id))).one_or_none()
    if row is None:
        raise not_found("scheduled call")
    return scheduled_out(row)


async def agent_and_contact(db: AsyncSession, agent_id: uuid.UUID, contact_id: uuid.UUID) -> tuple[Agent, Contact]:
    agent = await db.get(Agent, agent_id)
    contact = await db.get(Contact, contact_id)
    if agent is None:
        raise not_found("agent")
    if contact is None:
        raise not_found("contact")
    return agent, contact


async def fit_calling_hours(db: AsyncSession, org_id: uuid.UUID, contact: Contact, at: datetime,
                            move: bool) -> datetime:
    """`at` if it is inside calling hours in the contact's zone; else the next allowed time (move=True) or 409."""
    cal = await db.get(CalendarSettings, org_id)
    if cal is None:
        return at
    tz = await contact_zone(db, org_id, contact)
    holidays = holiday_dates(cal.holidays)
    reasons = time_reasons(at, tz, cal.calling_hours, holidays)
    if not reasons:
        return at
    soonest = next_allowed(at, tz, cal.calling_hours, holidays)
    if move and soonest:
        return soonest
    raise AppError("blocked", "That time is outside calling hours in the contact's time zone.", status=409,
                   fields={"reasons": reasons, "next_allowed_at": soonest.isoformat() if soonest else None})


async def create_scheduled(db: AsyncSession, org_id: uuid.UUID, user_id: uuid.UUID | None, agent_id: uuid.UUID,
                           contact_id: uuid.UUID, due_at: datetime, purpose: str, max_attempts: int,
                           source: str = "one_off", move: bool = False) -> ScheduledCall:
    _, contact = await agent_and_contact(db, agent_id, contact_id)
    due_at = await fit_calling_hours(db, org_id, contact, max(due_at, datetime.now(UTC)), move) \
        if source == "one_off" else due_at
    sc = ScheduledCall(org_id=org_id, agent_id=agent_id, contact_id=contact.id, due_at=due_at, source=source,
                       purpose=purpose, max_attempts=max_attempts, created_by=user_id)
    db.add(sc)
    await db.flush()
    return sc


async def contacts_for(db: AsyncSession, contact_ids: list[uuid.UUID], tag: str | None) -> list[uuid.UUID]:
    ids = list(contact_ids)
    if tag:
        ids += list(await db.scalars(select(Contact.id).where(Contact.tags.contains([tag]))))
    return list(dict.fromkeys(ids))


def rule_out(rule: CallRule, agent_name: str) -> CallRuleOut:
    return CallRuleOut(id=rule.id, agent_id=rule.agent_id, agent_name=agent_name, name=rule.name, rrule=rule.rrule,
                       time_zone=rule.time_zone, purpose=rule.purpose, audience=rule.audience, active=rule.active,
                       next_run_at=rule.next_run_at, last_run_at=rule.last_run_at, created_at=rule.created_at)


def schedule_rule(rule: CallRule, now: datetime) -> None:
    """Validate the RRULE (422 if broken) and set next_run_at."""
    upcoming = preview(rule.rrule, rule.time_zone, 1, now, rule.created_at or now)
    rule.next_run_at = upcoming[0] if upcoming else None


def campaign_out(c: Campaign, agent_name: str) -> CampaignOut:
    return CampaignOut(id=c.id, name=c.name, agent_id=c.agent_id, agent_name=agent_name, purpose=c.purpose,
                       status=c.status, window=c.window, max_attempts=c.max_attempts,
                       backoff_minutes=list(c.backoff_minutes), starts_on=c.starts_on, ends_on=c.ends_on,
                       created_at=c.created_at, updated_at=c.updated_at)


async def campaign_summary(db: AsyncSession, c: Campaign, agent_name: str) -> CampaignSummary:
    from app.scheduler.campaigns import counts

    attempts = (await db.execute(
        select(CallAttempt.result, func.count()).join(ScheduledCall, ScheduledCall.id == CallAttempt.scheduled_call_id)
        .where(ScheduledCall.source == "campaign", ScheduledCall.source_id == c.id)
        .group_by(CallAttempt.result))).all()
    by_result = dict(attempts)
    dialled = sum(n for r, n in by_result.items() if r not in ("blocked", "ringing"))
    rate = round(by_result.get("answered", 0) / dialled, 4) if dialled else None
    return CampaignSummary(**campaign_out(c, agent_name).model_dump(), counts=await counts(db, c.id),
                           answer_rate=rate)
