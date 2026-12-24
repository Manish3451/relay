"""The scheduler tick against Postgres: claims, the guard, rings, retries, rules, campaigns, outcomes."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.core.errors import AppError
from app.db.models import (
    Booking,
    CallAttempt,
    CallRule,
    Campaign,
    CampaignContact,
    Contact,
    DncNumber,
    ScheduledCall,
)
from app.db.session import org_session
from app.scheduler.campaigns import add_contacts, start_campaign
from app.scheduler.outcomes import (
    answer_attempt,
    decline_attempt,
    record_dial_result,
    record_outbound_result,
    ringing_calls,
)
from app.scheduler.worker import run_tick
from app.telephony.browser import BrowserDialer
from app.telephony.dialer import DialRequest, DialStart
from tests.act.conftest import World

NOON = datetime(2027, 1, 4, 17, tzinfo=UTC)  # Monday 12:00 New York
DIALER = BrowserDialer(45)


async def schedule(w: World, due: datetime = NOON, **kw) -> uuid.UUID:
    async with org_session(w.org_id) as s:
        sc = ScheduledCall(org_id=w.org_id, agent_id=w.agent_id, contact_id=kw.pop("contact_id", w.contact_id),
                           due_at=due, source=kw.pop("source", "one_off"), max_attempts=kw.pop("max_attempts", 3),
                           backoff_minutes=[15, 60], **kw)
        s.add(sc)
        await s.flush()
        return sc.id


async def get(w: World, sc_id: uuid.UUID) -> tuple[ScheduledCall, list[CallAttempt]]:
    async with org_session(w.org_id) as s:
        sc = await s.get(ScheduledCall, sc_id)
        attempts = list(await s.scalars(select(CallAttempt).where(CallAttempt.scheduled_call_id == sc_id)
                                        .order_by(CallAttempt.attempt_no)))
        return sc, attempts


async def test_due_call_rings_then_times_out_and_retries_until_given_up(world: World) -> None:
    sc_id = await schedule(world, max_attempts=2)
    report = await run_tick(NOON, DIALER, org_id=world.org_id)
    assert report.claimed == 1 and report.dialled == 1
    sc, attempts = await get(world, sc_id)
    assert sc.status == "calling" and attempts[0].result == "ringing"
    async with org_session(world.org_id) as s:
        assert len(await ringing_calls(s, NOON)) == 1

    report = await run_tick(NOON + timedelta(seconds=46), DIALER, org_id=world.org_id)
    sc, attempts = await get(world, sc_id)
    assert report.expired_rings == 1 and sc.status == "retrying" and attempts[0].result == "no_answer"
    assert sc.due_at == NOON + timedelta(seconds=46, minutes=15)

    await run_tick(sc.due_at, DIALER, org_id=world.org_id)
    await run_tick(sc.due_at + timedelta(minutes=1), DIALER, org_id=world.org_id)
    sc, attempts = await get(world, sc_id)
    assert sc.status == "no_answer" and [a.attempt_no for a in attempts] == [1, 2]


async def test_not_due_is_left_alone(world: World) -> None:
    await schedule(world, NOON + timedelta(hours=1))
    assert (await run_tick(NOON, DIALER, org_id=world.org_id)).claimed == 0


async def test_dnc_contact_is_blocked_never_dialled(world: World) -> None:
    async with org_session(world.org_id) as s:
        s.add(DncNumber(org_id=world.org_id, phone_e164="+15550142277"))
    sc_id = await schedule(world)
    report = await run_tick(NOON, DIALER, org_id=world.org_id)
    sc, attempts = await get(world, sc_id)
    assert report.blocked == 1 and report.dialled == 0
    assert sc.status == "blocked" and attempts[0].result == "blocked" and attempts[0].reason == "blocked: DNC"


async def test_outside_hours_waits_for_next_allowed_time(world: World) -> None:
    night = datetime(2027, 1, 5, 2, tzinfo=UTC)  # 21:00 New York
    sc_id = await schedule(world, night)
    report = await run_tick(night, DIALER, org_id=world.org_id)
    sc, attempts = await get(world, sc_id)
    assert report.deferred == 1 and attempts == [] and sc.status == "scheduled"
    assert sc.due_at == datetime(2027, 1, 5, 14, tzinfo=UTC) and sc.last_reason.startswith("waiting")


async def test_callback_skips_consent_but_not_dnc(world: World) -> None:
    async with org_session(world.org_id) as s:
        (await s.get(Contact, world.contact_id)).consent_outbound = False
    sc_id = await schedule(world, source="callback")
    await run_tick(NOON, DIALER, org_id=world.org_id)
    assert (await get(world, sc_id))[0].status == "calling"


async def test_two_workers_at_once_dial_each_attempt_once(world: World) -> None:
    ids = [await schedule(world) for _ in range(5)]
    reports = await asyncio.gather(*(run_tick(NOON, DIALER, org_id=world.org_id) for _ in range(4)))
    assert sum(r.dialled for r in reports) == 5
    async with org_session(world.org_id) as s:
        n = await s.scalar(select(func.count()).select_from(CallAttempt).where(CallAttempt.scheduled_call_id.in_(ids)))
    assert n == 5


class BrokenDialer:
    name = "broken"

    async def dial(self, request: DialRequest, now: datetime) -> DialStart:
        return DialStart(result="failed", reason="carrier said no")


async def test_failed_dial_retries(world: World) -> None:
    sc_id = await schedule(world)
    report = await run_tick(NOON, BrokenDialer(), org_id=world.org_id)
    sc, attempts = await get(world, sc_id)
    assert report.retried == 1 and sc.status == "retrying" and attempts[0].reason == "carrier said no"


async def test_answer_then_outcome_done(world: World) -> None:
    sc_id = await schedule(world)
    await run_tick(NOON, DIALER, org_id=world.org_id)
    attempt = (await get(world, sc_id))[1][0]
    ringing = await answer_attempt(attempt.id, NOON + timedelta(seconds=5))
    assert ringing.contact_name == "Dana Reyes" and ringing.agent_name == "Front desk"
    with pytest.raises(AppError):
        await answer_attempt(attempt.id, NOON + timedelta(seconds=6))
    assert await record_outbound_result(attempt.id, world.call_id, "booked", NOON + timedelta(minutes=2)) == "done"
    sc, attempts = await get(world, sc_id)
    assert attempts[0].call_id == world.call_id and attempts[0].result == "answered"
    # the ring expiring afterwards changes nothing
    await run_tick(NOON + timedelta(minutes=5), DIALER, org_id=world.org_id)
    assert (await get(world, sc_id))[0].status == "done"


async def test_voicemail_decline_and_status_callbacks_retry(world: World) -> None:
    for action in ("voicemail", "decline", "busy"):
        sc_id = await schedule(world)
        await run_tick(NOON, DIALER, org_id=world.org_id)
        attempt = (await get(world, sc_id))[1][0]
        if action == "voicemail":
            await answer_attempt(attempt.id, NOON)
            assert await record_outbound_result(attempt.id, None, "voicemail", NOON) == "retrying"
        elif action == "decline":
            await decline_attempt(attempt.id, NOON)
        else:
            await record_dial_result(attempt.id, "busy", "line busy", NOON)
            await record_dial_result(attempt.id, "no_answer", None, NOON)  # late duplicate: ignored
        sc, attempts = await get(world, sc_id)
        assert sc.status == "retrying" and attempts[0].result in ("no_answer", "busy")


async def test_rule_expands_tomorrows_bookings_once(world: World) -> None:
    async with org_session(world.org_id) as s:
        b = Booking(org_id=world.org_id, contact_id=world.contact_id, resource_id=world.tech_a,
                    service_id=world.service_id, starts_at=datetime(2027, 1, 5, 15, tzinfo=UTC),
                    ends_at=datetime(2027, 1, 5, 16, tzinfo=UTC), idempotency_key="r1")
        rule = CallRule(org_id=world.org_id, agent_id=world.agent_id, name="Reminders",
                        rrule="FREQ=DAILY;BYHOUR=11;BYMINUTE=0", time_zone="America/New_York", purpose="Reminder",
                        audience={"kind": "tomorrow_bookings"}, created_at=NOON - timedelta(days=3),
                        last_run_at=NOON - timedelta(hours=2))
        s.add_all([b, rule])
    first = await run_tick(NOON, DIALER, org_id=world.org_id)  # 11:00 NY passed since last run
    again = await run_tick(NOON, DIALER, org_id=world.org_id)
    assert first.expanded_rules == 1 and again.expanded_rules == 0
    async with org_session(world.org_id) as s:
        sc = await s.scalar(select(ScheduledCall).where(ScheduledCall.source == "rule"))
        rule = await s.scalar(select(CallRule))
    assert sc.purpose.startswith("Reminder: Boiler repair at Tue 05 Jan, 10 AM")
    assert sc.due_at == datetime(2027, 1, 4, 16, tzinfo=UTC)
    assert rule.next_run_at == datetime(2027, 1, 5, 16, tzinfo=UTC)


async def test_campaign_spreads_blocks_dnc_and_pauses(world: World) -> None:
    async with org_session(world.org_id) as s:
        others = [Contact(org_id=world.org_id, name=f"P{i}", phone_e164=f"+1555020{i:04d}", consent_outbound=True,
                          time_zone="America/New_York") for i in range(3)]
        s.add_all(others)
        s.add(DncNumber(org_id=world.org_id, phone_e164=others[2].phone_e164))
        campaign = Campaign(org_id=world.org_id, name="Tune-up", agent_id=world.agent_id, purpose="Offer a tune-up",
                            window={"days": ["mon", "tue"], "start": "12:00", "end": "12:04"}, max_attempts=2,
                            backoff_minutes=[15])
        s.add(campaign)
        await s.flush()
        await add_contacts(s, campaign, [c.id for c in others])
        assert await start_campaign(s, campaign, NOON - timedelta(hours=3)) == 3
        campaign_id = campaign.id
        dues = sorted((await s.scalars(select(ScheduledCall.due_at))).all())
    # 2 minutes apart from 12:00; the third does not fit before 12:04 and rolls to Tuesday 12:00.
    assert dues == [NOON, NOON + timedelta(minutes=2), NOON + timedelta(days=1)]

    async with org_session(world.org_id) as s:
        (await s.get(Campaign, campaign_id)).status = "paused"
    assert (await run_tick(NOON + timedelta(minutes=3), DIALER, org_id=world.org_id)).claimed == 0
    async with org_session(world.org_id) as s:
        (await s.get(Campaign, campaign_id)).status = "running"
    assert (await run_tick(NOON + timedelta(minutes=3), DIALER, org_id=world.org_id)).dialled == 2
    report = await run_tick(NOON + timedelta(days=1), DIALER, org_id=world.org_id)
    assert report.blocked == 1
    async with org_session(world.org_id) as s:
        statuses = sorted((await s.scalars(select(CampaignContact.status))).all())
    assert statuses == ["blocked", "scheduled", "scheduled"]  # the two unanswered ones wait for a retry


async def test_other_orgs_are_not_touched_by_an_org_tick(world: World) -> None:
    from app.db.models import Org
    from app.db.session import system_session
    from tests.act.conftest import build_world

    async with system_session() as s:
        other = Org(name="Other", slug="other-org", time_zone="UTC")
        s.add(other)
        await s.flush()
    w2 = await build_world(other.id)
    await schedule(w2)
    assert (await run_tick(NOON, DIALER, org_id=world.org_id)).claimed == 0
    assert (await run_tick(NOON, DIALER, org_id=w2.org_id)).claimed == 1
