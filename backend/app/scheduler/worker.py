"""The scheduler tick: everything time-driven, in one function that is safe to run anywhere, any number of times.

    run_tick(now)
      1. rings nobody answered (ring lease expired)          → no_answer → retry with backoff, or give up
      2. recurring rules that came due                        → new scheduled_calls rows (deduped)
      3. CLAIM due calls: SELECT ... FOR UPDATE SKIP LOCKED   → two workers never take the same row
           compliance guard: DNC / no consent                 → attempt "blocked: DNC", call blocked (never dialled)
                             outside hours / holiday          → wait: due_at = next allowed time (no attempt used)
           allowed                                            → attempt n+1 row COMMITTED before dialling
      4. dial each claimed attempt through the Dialer port    → ringing (with a lease) or failed → retry
      5. calendar copies that failed earlier                  → pushed again
      6. webhooks due                                         → delivered / retried
      7. campaigns with nobody left to call                   → done

Why commit the attempt BEFORE dialling: UNIQUE (scheduled_call_id, attempt_no) means attempt n can exist once.
A worker that crashes after dialling never dials attempt n again; the lease expires and attempt n+1 follows.

In production a Modal cron calls run_tick every minute (modal_app.py). Locally:
    uv run python -m app.scheduler.worker          # one tick
    uv run python -m app.scheduler.worker --loop   # every SCHEDULER_INTERVAL_S seconds
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import exists, or_, select

from app.calendar.port import CalendarPort
from app.calendar.provider import get_calendar
from app.calendar.service import push_booking
from app.core.config import get_settings
from app.db.models import Agent, Booking, CallAttempt, Campaign, Contact, ScheduledCall
from app.db.session import system_session
from app.scheduler.campaigns import finish_campaigns
from app.scheduler.compliance import check_outbound, contact_zone
from app.scheduler.policy import after_failed_try, sync_campaign_contact
from app.scheduler.rules import expand_rules
from app.scheduler.windows import in_window, next_window_open
from app.telephony.dialer import Dialer, DialRequest, build_dialer
from app.webhooks.sender import deliver_pending

log = logging.getLogger(__name__)
CLAIM_LIMIT = 50
AGENT_PAUSED_WAIT = timedelta(minutes=15)


@dataclass
class TickReport:
    expanded_rules: int = 0
    claimed: int = 0
    dialled: int = 0
    blocked: int = 0
    deferred: int = 0  # outside calling hours / campaign window: moved to the next allowed time
    expired_rings: int = 0
    retried: int = 0
    calendar_pushed: int = 0
    webhooks_sent: int = 0
    campaigns_done: int = 0


async def _expire_rings(now: datetime, report: TickReport, org_id: uuid.UUID | None = None) -> None:
    async with system_session() as s:
        query = (select(CallAttempt, ScheduledCall)
                 .join(ScheduledCall, ScheduledCall.id == CallAttempt.scheduled_call_id)
                 .where(CallAttempt.result == "ringing", CallAttempt.ring_expires_at <= now))
        if org_id:
            query = query.where(CallAttempt.org_id == org_id)
        rows = (await s.execute(query.with_for_update(skip_locked=True, of=[CallAttempt, ScheduledCall]))).all()
        for attempt, sc in rows:
            attempt.result, attempt.reason, attempt.ended_at = "no_answer", "no answer", now
            report.expired_rings += 1
            report.retried += after_failed_try(sc, "no_answer", now)
            await sync_campaign_contact(s, sc)


async def _claim(now: datetime, ring_lease: timedelta, report: TickReport, limit: int,
                 org_id: uuid.UUID | None = None) -> list[DialRequest]:
    """Lock due rows, run the guard, and commit one attempt row per call that may be dialled."""
    to_dial: list[DialRequest] = []
    campaign_running = exists(select(Campaign.id).where(Campaign.id == ScheduledCall.source_id,
                                                        Campaign.status == "running"))
    query = select(ScheduledCall).where(ScheduledCall.status.in_(("scheduled", "retrying")),
                                        ScheduledCall.due_at <= now,
                                        or_(ScheduledCall.source != "campaign", campaign_running))
    if org_id:
        query = query.where(ScheduledCall.org_id == org_id)
    async with system_session() as s:
        due = list(await s.scalars(query.order_by(ScheduledCall.due_at).limit(limit)
                                   .with_for_update(skip_locked=True, of=ScheduledCall)))
        for sc in due:
            report.claimed += 1
            contact = await s.get(Contact, sc.contact_id)
            agent = await s.get(Agent, sc.agent_id)
            assert contact is not None and agent is not None  # FKs
            if agent.status == "paused":
                sc.due_at, sc.last_reason = now + AGENT_PAUSED_WAIT, "waiting: agent paused"
                report.deferred += 1
                continue
            if sc.source == "campaign":
                campaign = await s.get(Campaign, sc.source_id)
                tz = await contact_zone(s, sc.org_id, contact)
                if campaign and not in_window(now, campaign.window, tz):
                    nxt = next_window_open(now, campaign.window, tz, campaign.starts_on, campaign.ends_on)
                    if nxt is None:
                        sc.status, sc.last_reason = "failed", "campaign window ended"
                    else:
                        sc.due_at, sc.last_reason = nxt, "waiting: outside campaign window"
                        report.deferred += 1
                    await sync_campaign_contact(s, sc)
                    continue
            verdict = await check_outbound(s, sc.org_id, contact, now, caller_requested=sc.source == "callback")
            if not verdict.allowed and verdict.next_allowed_at is not None:
                sc.due_at = verdict.next_allowed_at
                sc.last_reason = "waiting: " + verdict.blocked_text().removeprefix("blocked: ")
                report.deferred += 1
                continue
            sc.attempts += 1
            attempt = CallAttempt(org_id=sc.org_id, scheduled_call_id=sc.id, attempt_no=sc.attempts,
                                  result="ringing", started_at=now)
            if not verdict.allowed:
                attempt.result, attempt.reason, attempt.ended_at = "blocked", verdict.blocked_text(), now
                sc.status, sc.last_reason = "blocked", verdict.blocked_text()
                report.blocked += 1
            else:
                attempt.ring_expires_at = now + ring_lease  # a lease: if the dial never reports, it times out
                sc.status = "calling"
            s.add(attempt)
            await s.flush()
            await sync_campaign_contact(s, sc)
            if verdict.allowed:
                to_dial.append(DialRequest(attempt.id, sc.id, sc.org_id, sc.agent_id, contact.id,
                                           contact.phone_e164, sc.purpose))
    return to_dial


async def _dial(dialer: Dialer, requests: list[DialRequest], now: datetime, report: TickReport) -> None:
    for req in requests:
        start = None
        reason = "dial failed"
        try:
            start = await dialer.dial(req, now)
            reason = start.reason or reason
        except Exception as exc:  # one broken dial must not stop the others
            log.exception("dial failed for attempt %s", req.attempt_id)
            reason = type(exc).__name__
        async with system_session() as s:
            attempt = await s.get(CallAttempt, req.attempt_id, with_for_update=True)
            sc = await s.get(ScheduledCall, req.scheduled_call_id, with_for_update=True)
            assert attempt is not None and sc is not None
            if start is not None and start.result == "ringing":
                attempt.ring_expires_at = start.ring_expires_at or attempt.ring_expires_at
                report.dialled += 1
                if start.provider_sid:
                    log.info("attempt %s dialled, provider sid %s", req.attempt_id, start.provider_sid)
                continue
            attempt.result, attempt.ended_at, attempt.reason = "failed", now, reason
            report.retried += after_failed_try(sc, "failed", now)
            await sync_campaign_contact(s, sc)


async def _push_calendar(port: CalendarPort, report: TickReport) -> None:
    if port.name == "builtin":
        return
    async with system_session() as s:
        pending = (await s.execute(select(Booking.org_id, Booking.id).where(
            Booking.sync_status == "pending_push", Booking.status == "confirmed").limit(CLAIM_LIMIT))).all()
    for org_id, booking_id in pending:
        if await push_booking(org_id, booking_id, port) == "pushed":
            report.calendar_pushed += 1


async def run_tick(now: datetime | None = None, dialer: Dialer | None = None, calendar: CalendarPort | None = None,
                   limit: int = CLAIM_LIMIT, org_id: uuid.UUID | None = None) -> TickReport:
    """One tick. org_id = only that org's rings, rules and due calls, no cross-org housekeeping (evals);
    None = the full tick over every org (cron)."""
    now = now or datetime.now(UTC)
    settings = get_settings()
    dialer = dialer or build_dialer(settings)
    report = TickReport()
    await _expire_rings(now, report, org_id)
    async with system_session() as s:
        report.expanded_rules = await expand_rules(s, now, org_id)
    requests = await _claim(now, timedelta(seconds=settings.ring_timeout_s), report, limit, org_id)
    await _dial(dialer, requests, now, report)
    if org_id is None:  # cross-org housekeeping: a scoped tick (evals) must not touch other orgs
        await _push_calendar(calendar or get_calendar(), report)
        report.webhooks_sent = await deliver_pending(now)
        async with system_session() as s:
            report.campaigns_done = await finish_campaigns(s)
    return report


async def run_forever(interval_s: int) -> None:
    """Tick every interval_s seconds until cancelled (local dev: SCHEDULER_IN_APP=true, or --loop)."""
    while True:
        try:
            report = await run_tick()
            if any(asdict(report).values()):
                log.info("scheduler tick: %s", asdict(report))
        except Exception:
            log.exception("scheduler tick failed; trying again next interval")
        await asyncio.sleep(interval_s)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Relay scheduler tick.")
    parser.add_argument("--loop", action="store_true", help="keep ticking every SCHEDULER_INTERVAL_S seconds")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    if args.loop:
        asyncio.run(run_forever(get_settings().scheduler_interval_s))
    else:
        print(asdict(asyncio.run(run_tick())))


if __name__ == "__main__":
    main()
