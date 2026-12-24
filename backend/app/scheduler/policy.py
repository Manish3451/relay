"""What happens to a scheduled call after each try. One function, used by the tick, the browser pretend phone
and Twilio's status callback alike, so every path retries the same way.

    no_answer / busy / failed ── tries left? ── yes ─► status retrying, due_at = now + backoff
                                             └─ no ──► status no_answer | busy | failed (final)
    blocked                   ─► status blocked (final; the attempt row says why)
    done                      ─► status done

A campaign's contact row mirrors its scheduled call (campaign_contacts.status) so the campaign page can count.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import CampaignContact, ScheduledCall
from app.scheduler.windows import backoff_delay

CONTACT_STATUS = {"done": "done", "blocked": "blocked", "no_answer": "failed", "busy": "failed", "failed": "failed",
                  "cancelled": "failed", "scheduled": "scheduled", "retrying": "scheduled", "calling": "scheduled"}
READABLE = {"no_answer": "no answer", "busy": "busy", "failed": "failed"}


def after_failed_try(sc: ScheduledCall, result: str, now: datetime) -> bool:
    """Apply a no_answer / busy / failed try. Returns True when a retry was scheduled."""
    sc.last_reason = READABLE.get(result, result)
    if sc.attempts < sc.max_attempts:
        sc.status = "retrying"
        sc.due_at = now + backoff_delay(sc.attempts, list(sc.backoff_minutes or []))
        return True
    sc.status = result if result in ("no_answer", "busy") else "failed"
    return False


async def sync_campaign_contact(session: AsyncSession, sc: ScheduledCall) -> None:
    if sc.source != "campaign" or sc.source_id is None:
        return
    cc = await session.scalar(select(CampaignContact).where(
        CampaignContact.campaign_id == sc.source_id, CampaignContact.contact_id == sc.contact_id))
    if cc is not None:
        cc.status = CONTACT_STATUS.get(sc.status, cc.status)
