"""Campaigns: a contact list, a window and retries. Start schedules one call per contact; pause holds them."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Query, Response
from sqlalchemy import func, select

from app.api.deps import Ctx, Db, require_role
from app.core.errors import AppError, not_found
from app.db.models import Agent, CallAttempt, Campaign, Contact, ScheduledCall
from app.scheduler.campaigns import add_contacts, start_campaign
from app.scheduler.schemas import (
    CampaignAttemptOut,
    CampaignContactsIn,
    CampaignIn,
    CampaignPatch,
    CampaignSummary,
)
from app.scheduler.service import campaign_summary, contacts_for
from app.schemas.common import Page

router = APIRouter(prefix="/v1/campaigns", tags=["outbound"])


async def _get(db, campaign_id: uuid.UUID) -> tuple[Campaign, str]:
    row = (await db.execute(select(Campaign, Agent.name).join(Agent, Agent.id == Campaign.agent_id)
                            .where(Campaign.id == campaign_id))).one_or_none()
    if row is None:
        raise not_found("campaign")
    return row[0], row[1]


@router.get("", response_model=list[CampaignSummary])
async def list_campaigns(ctx: Ctx, db: Db) -> list[CampaignSummary]:
    rows = await db.execute(select(Campaign, Agent.name).join(Agent, Agent.id == Campaign.agent_id)
                            .order_by(Campaign.created_at.desc()))
    return [await campaign_summary(db, c, name) for c, name in rows]


@router.post("", response_model=CampaignSummary, status_code=201, dependencies=[require_role("member")])
async def create(body: CampaignIn, ctx: Ctx, db: Db) -> CampaignSummary:
    agent = await db.get(Agent, body.agent_id)
    if agent is None:
        raise not_found("agent")
    if body.starts_on and body.ends_on and body.ends_on < body.starts_on:
        raise AppError("invalid", "The campaign ends before it starts.", status=422)
    campaign = Campaign(org_id=ctx.org_id, name=body.name, agent_id=agent.id, purpose=body.purpose,
                        window=body.window.model_dump(), max_attempts=body.max_attempts,
                        backoff_minutes=body.backoff_minutes, starts_on=body.starts_on, ends_on=body.ends_on)
    db.add(campaign)
    await db.flush()
    await add_contacts(db, campaign, await contacts_for(db, body.contact_ids, body.tag))
    await db.refresh(campaign)
    return await campaign_summary(db, campaign, agent.name)


@router.get("/{campaign_id}", response_model=CampaignSummary)
async def read(campaign_id: uuid.UUID, ctx: Ctx, db: Db) -> CampaignSummary:
    campaign, agent_name = await _get(db, campaign_id)
    return await campaign_summary(db, campaign, agent_name)


@router.patch("/{campaign_id}", response_model=CampaignSummary, dependencies=[require_role("member")])
async def update(campaign_id: uuid.UUID, body: CampaignPatch, ctx: Ctx, db: Db) -> CampaignSummary:
    campaign, agent_name = await _get(db, campaign_id)
    data = body.model_dump(exclude_unset=True)
    if "agent_id" in data:
        agent = await db.get(Agent, data["agent_id"])
        if agent is None:
            raise not_found("agent")
        agent_name = agent.name
    for field, value in data.items():  # model_dump already turned the window into a plain dict
        setattr(campaign, field, value)
    await db.flush()
    await db.refresh(campaign)
    return await campaign_summary(db, campaign, agent_name)


@router.delete("/{campaign_id}", status_code=204, dependencies=[require_role("member")])
async def delete(campaign_id: uuid.UUID, ctx: Ctx, db: Db) -> Response:
    campaign, _ = await _get(db, campaign_id)
    open_calls = await db.scalars(select(ScheduledCall).where(
        ScheduledCall.source == "campaign", ScheduledCall.source_id == campaign.id,
        ScheduledCall.status.in_(("scheduled", "retrying"))))
    for sc in open_calls:
        sc.status = "cancelled"
    await db.delete(campaign)
    return Response(status_code=204)


@router.post("/{campaign_id}/contacts", dependencies=[require_role("member")])
async def contacts(campaign_id: uuid.UUID, body: CampaignContactsIn, ctx: Ctx, db: Db) -> dict[str, Any]:
    campaign, _ = await _get(db, campaign_id)
    added = await add_contacts(db, campaign, await contacts_for(db, body.contact_ids, body.tag))
    if campaign.status == "running":
        await start_campaign(db, campaign)  # newcomers get their calls at once
    return {"added": added}


@router.post("/{campaign_id}/start", response_model=CampaignSummary, dependencies=[require_role("member")])
async def start(campaign_id: uuid.UUID, ctx: Ctx, db: Db) -> CampaignSummary:
    campaign, agent_name = await _get(db, campaign_id)
    await start_campaign(db, campaign)
    await db.flush()
    await db.refresh(campaign)
    return await campaign_summary(db, campaign, agent_name)


@router.post("/{campaign_id}/pause", response_model=CampaignSummary, dependencies=[require_role("member")])
async def pause(campaign_id: uuid.UUID, ctx: Ctx, db: Db) -> CampaignSummary:
    campaign, agent_name = await _get(db, campaign_id)
    if campaign.status != "running":
        raise AppError("conflict", "Only a running campaign can be paused.", status=409)
    campaign.status = "paused"
    await db.flush()
    await db.refresh(campaign)
    return await campaign_summary(db, campaign, agent_name)


@router.get("/{campaign_id}/attempts", response_model=Page[CampaignAttemptOut])
async def attempts(campaign_id: uuid.UUID, ctx: Ctx, db: Db, limit: Annotated[int, Query(ge=1, le=500)] = 100,
                   offset: Annotated[int, Query(ge=0)] = 0) -> Page[CampaignAttemptOut]:
    await _get(db, campaign_id)
    where = (ScheduledCall.source == "campaign", ScheduledCall.source_id == campaign_id)
    base = (select(CallAttempt, Contact.name, Contact.phone_e164)
            .join(ScheduledCall, ScheduledCall.id == CallAttempt.scheduled_call_id)
            .join(Contact, Contact.id == ScheduledCall.contact_id).where(*where))
    total = await db.scalar(select(func.count()).select_from(CallAttempt).join(
        ScheduledCall, ScheduledCall.id == CallAttempt.scheduled_call_id).where(*where))
    rows = await db.execute(base.order_by(CallAttempt.started_at.desc()).limit(limit).offset(offset))
    items = [CampaignAttemptOut(id=a.id, attempt_no=a.attempt_no, result=a.result, reason=a.reason,
                                call_id=a.call_id, started_at=a.started_at, ended_at=a.ended_at,
                                contact_name=name, contact_phone=phone, scheduled_call_id=a.scheduled_call_id)
             for a, name, phone in rows]
    return Page(items=items, total=total or 0)
