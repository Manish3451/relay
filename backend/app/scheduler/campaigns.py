"""Campaigns: a contact list + a window + retries. Starting one writes one scheduled call per contact.

    start ─► for each pending contact, in the contact's own time zone:
               first moment inside the window (and the campaign dates) ─► + i × PACE (rolls into the next window)
               ─► scheduled_calls row (source=campaign, the campaign's max tries and backoff)
    pause ─► the tick skips the campaign's calls (nothing is deleted); start again resumes them
    done  ─► when every contact is done, failed or blocked

Compliance is NOT decided here: a do-not-call contact still gets its row, and the guard blocks it at dial time,
so the campaign page shows "blocked: DNC" instead of the contact silently vanishing.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.models import Campaign, CampaignContact, Contact, ScheduledCall
from app.scheduler.compliance import contact_zone
from app.scheduler.windows import next_window_open, spread

PACE = timedelta(minutes=2)  # gap between two contacts of one campaign in one time zone
TERMINAL = ("done", "failed", "blocked")


async def add_contacts(session: AsyncSession, campaign: Campaign, contact_ids: list[uuid.UUID]) -> int:
    existing = set(await session.scalars(select(CampaignContact.contact_id).where(
        CampaignContact.campaign_id == campaign.id)))
    valid = list(await session.scalars(select(Contact.id).where(Contact.id.in_(contact_ids))))
    added = 0
    for cid in valid:
        if cid not in existing:
            session.add(CampaignContact(org_id=campaign.org_id, campaign_id=campaign.id, contact_id=cid))
            existing.add(cid)
            added += 1
    await session.flush()
    return added


async def start_campaign(session: AsyncSession, campaign: Campaign, now: datetime | None = None) -> int:
    """Set the campaign running and schedule every contact not yet scheduled. Returns how many were scheduled."""
    now = now or datetime.now(UTC)
    if campaign.status == "done":
        raise AppError("conflict", "This campaign has finished.", status=409)
    campaign.status = "running"
    pending = (await session.execute(
        select(CampaignContact, Contact).join(Contact, Contact.id == CampaignContact.contact_id)
        .where(CampaignContact.campaign_id == campaign.id, CampaignContact.status == "pending")
        .order_by(Contact.name, Contact.id))).all()
    per_zone: dict[str, int] = {}
    scheduled = 0
    for cc, contact in pending:
        tz = await contact_zone(session, campaign.org_id, contact)
        first = next_window_open(now, campaign.window, tz, campaign.starts_on, campaign.ends_on)
        index = per_zone.get(tz.key, 0)
        due = spread(first, index, PACE, campaign.window, tz, campaign.ends_on) if first else None
        if due is None:
            cc.status = "failed"  # the campaign's dates leave no window for this contact
            continue
        per_zone[tz.key] = index + 1
        sc = ScheduledCall(org_id=campaign.org_id, agent_id=campaign.agent_id, contact_id=contact.id, due_at=due,
                           source="campaign", source_id=campaign.id, purpose=campaign.purpose,
                           max_attempts=campaign.max_attempts, backoff_minutes=list(campaign.backoff_minutes),
                           dedupe_key=f"campaign:{campaign.id}:{contact.id}")
        session.add(sc)
        await session.flush()
        cc.status, cc.scheduled_call_id = "scheduled", sc.id
        scheduled += 1
    await session.flush()
    return scheduled


async def counts(session: AsyncSession, campaign_id: uuid.UUID) -> dict[str, int]:
    rows = await session.execute(select(CampaignContact.status, func.count()).where(
        CampaignContact.campaign_id == campaign_id).group_by(CampaignContact.status))
    out = {"contacts": 0, "pending": 0, "scheduled": 0, "done": 0, "failed": 0, "blocked": 0}
    for status, n in rows:
        out[status] = n
        out["contacts"] += n
    return out


async def finish_campaigns(session: AsyncSession) -> int:
    """Mark running campaigns done when no contact is left to call. Returns how many finished."""
    finished = 0
    for campaign in await session.scalars(select(Campaign).where(Campaign.status == "running")):
        c = await counts(session, campaign.id)
        if c["contacts"] and sum(c[s] for s in TERMINAL) == c["contacts"]:
            campaign.status = "done"
            finished += 1
    return finished
