"""Dashboard numbers, straight from calls, turns, tool_runs and call_attempts.

Days and hours are counted in the org's time zone (a call at 23:30 in New York belongs to that day there, not to
the next UTC day). Medians and P95 use Postgres percentile_cont over the agent turns that have a first-audio time.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import Integer, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Call, CallAttempt, Org, ToolRun, Turn
from app.schemas.analytics import Analytics, Daily, HourCount, OutcomeCount, StageLatency, ToolStat, Totals


def _ms(value: float | None) -> int | None:
    return round(value) if value is not None else None


def _rate(part: int, whole: int) -> float:
    return round(part / whole, 4) if whole else 0.0


async def compute(session: AsyncSession, org_id: uuid.UUID, start: datetime | None, end: datetime | None,
                  agent_id: uuid.UUID | None) -> Analytics:
    end = end or datetime.now(UTC)
    start = start or end - timedelta(days=30)
    org = await session.get(Org, org_id)
    zone = org.time_zone if org else "UTC"

    in_range = [Call.org_id == org_id, Call.started_at >= start, Call.started_at < end]
    if agent_id:
        in_range.append(Call.agent_id == agent_id)
    calls = select(Call.id).where(*in_range).subquery()

    row = (await session.execute(select(
        func.count(),
        func.count().filter(Call.direction == "inbound"),
        func.count().filter(Call.direction == "outbound"),
        func.count().filter(Call.outcome == "booked"),
        func.count().filter(Call.outcome == "transferred"),
        func.count().filter(Call.outcome == "callback_scheduled"),
        func.avg(Call.duration_ms),
    ).where(*in_range))).one()
    n_calls, inbound, outbound, booked, transferred, callbacks, avg_ms = row

    lat = (await session.execute(select(
        func.percentile_cont(0.5).within_group(Turn.first_audio_ms),
        func.percentile_cont(0.95).within_group(Turn.first_audio_ms),
        func.percentile_cont(0.5).within_group(Turn.vad_ms),
        func.percentile_cont(0.5).within_group(Turn.stt_ms),
        func.percentile_cont(0.5).within_group(Turn.llm_ms),
        func.percentile_cont(0.5).within_group(Turn.tool_ms),
        func.percentile_cont(0.5).within_group(Turn.tts_ms),
        func.count().filter(Turn.interrupted.is_(True)),
    ).where(Turn.org_id == org_id, Turn.call_id.in_(select(calls.c.id))))).one()

    tool_rows = (await session.execute(
        select(ToolRun.tool, func.count(), func.count().filter(ToolRun.ok.is_(True)),
               func.percentile_cont(0.5).within_group(ToolRun.ms))
        .where(ToolRun.org_id == org_id, ToolRun.call_id.in_(select(calls.c.id)))
        .group_by(ToolRun.tool).order_by(func.count().desc()))).all()
    tool_runs = sum(r[1] for r in tool_rows)
    tool_ok = sum(r[2] for r in tool_rows)

    attempts = (await session.execute(
        select(func.count().filter(CallAttempt.result == "answered"),
               func.count().filter(CallAttempt.result.in_(("answered", "no_answer", "busy"))))
        .where(CallAttempt.org_id == org_id, CallAttempt.started_at >= start, CallAttempt.started_at < end))).one()

    local_day = func.date(func.timezone(zone, Call.started_at))
    day_rows = {d: (c, b, t) for d, c, b, t in (await session.execute(
        select(local_day, func.count(), func.count().filter(Call.outcome == "booked"),
               func.count().filter(Call.outcome == "transferred"))
        .where(*in_range).group_by(local_day))).all()}
    first_day = min([_local_date(start, zone), *day_rows])
    last_day = _local_date(end, zone)
    daily = []
    d = max(first_day, last_day - timedelta(days=366))
    while d <= last_day:
        c, b, t = day_rows.get(d, (0, 0, 0))
        daily.append(Daily(date=d, calls=c, booked=b, transferred=t))
        d += timedelta(days=1)

    hour = cast(func.extract("hour", func.timezone(zone, Call.started_at)), Integer)
    hours = {h: c for h, c in (await session.execute(select(hour, func.count()).where(*in_range)
                                                       .group_by(hour))).all()}
    outcomes = (await session.execute(select(Call.outcome, func.count()).where(*in_range, Call.outcome.is_not(None))
                                      .group_by(Call.outcome).order_by(func.count().desc()))).all()

    return Analytics(
        totals=Totals(calls=n_calls, inbound=inbound, outbound=outbound,
                      answered_rate=_rate(attempts[0], attempts[1]), booked=booked, transferred=transferred,
                      callbacks=callbacks, booking_rate=_rate(booked, n_calls), avg_duration_ms=_ms(avg_ms),
                      p50_first_audio_ms=_ms(lat[0]), p95_first_audio_ms=_ms(lat[1]),
                      tool_success_rate=_rate(tool_ok, tool_runs), interruptions=lat[7]),
        daily=daily,
        outcomes=[OutcomeCount(outcome=o, count=c) for o, c in outcomes],
        latency=StageLatency(vad=_ms(lat[2]), stt=_ms(lat[3]), llm=_ms(lat[4]), tool=_ms(lat[5]), tts=_ms(lat[6])),
        tools=[ToolStat(tool=t, runs=n, ok_rate=_rate(ok, n), p50_ms=_ms(p50)) for t, n, ok, p50 in tool_rows],
        hours=[HourCount(hour=h, calls=hours.get(h, 0)) for h in range(24)],
    )


def _local_date(moment: datetime, zone: str) -> date:
    return moment.astimezone(ZoneInfo(zone)).date()
