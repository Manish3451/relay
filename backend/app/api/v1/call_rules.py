"""Recurring call rules ("every Monday at 9, remind tomorrow's bookings"). The scheduler tick expands them."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query, Response
from sqlalchemy import select

from app.api.deps import Ctx, Db, require_role
from app.calendar.schemas import check_zone
from app.core.errors import AppError, not_found
from app.db.models import Agent, CallRule
from app.scheduler.rules import preview
from app.scheduler.schemas import CallRuleIn, CallRuleOut, CallRulePatch
from app.scheduler.service import rule_out, schedule_rule

router = APIRouter(prefix="/v1/call-rules", tags=["outbound"])


async def _get(db, rule_id: uuid.UUID) -> tuple[CallRule, str]:
    row = (await db.execute(select(CallRule, Agent.name).join(Agent, Agent.id == CallRule.agent_id)
                            .where(CallRule.id == rule_id))).one_or_none()
    if row is None:
        raise not_found("call rule")
    return row[0], row[1]


@router.get("", response_model=list[CallRuleOut])
async def list_rules(ctx: Ctx, db: Db) -> list[CallRuleOut]:
    rows = await db.execute(select(CallRule, Agent.name).join(Agent, Agent.id == CallRule.agent_id)
                            .order_by(CallRule.created_at))
    return [rule_out(r, name) for r, name in rows]


@router.get("/preview")
async def preview_rule(ctx: Ctx, rrule: str, time_zone: str = "UTC",
                       count: Annotated[int, Query(ge=1, le=20)] = 5) -> dict[str, Any]:
    try:
        check_zone(time_zone)
    except ValueError as exc:
        raise AppError("invalid", str(exc), status=422) from exc
    now = datetime.now(UTC)
    return {"next": [t.isoformat() for t in preview(rrule, time_zone, count, now, now)]}


@router.post("", response_model=CallRuleOut, status_code=201, dependencies=[require_role("member")])
async def create(body: CallRuleIn, ctx: Ctx, db: Db) -> CallRuleOut:
    agent = await db.get(Agent, body.agent_id)
    if agent is None:
        raise not_found("agent")
    now = datetime.now(UTC)
    rule = CallRule(org_id=ctx.org_id, agent_id=agent.id, name=body.name, rrule=body.rrule,
                    time_zone=body.time_zone, purpose=body.purpose, audience=body.audience.model_dump(mode="json"),
                    active=body.active, created_at=now, last_run_at=now)
    schedule_rule(rule, now)
    db.add(rule)
    await db.flush()
    return rule_out(rule, agent.name)


@router.patch("/{rule_id}", response_model=CallRuleOut, dependencies=[require_role("member")])
async def update(rule_id: uuid.UUID, body: CallRulePatch, ctx: Ctx, db: Db) -> CallRuleOut:
    rule, agent_name = await _get(db, rule_id)
    data = body.model_dump(exclude_unset=True, mode="json")
    for field, value in data.items():
        setattr(rule, field, value)
    if {"rrule", "time_zone", "active"} & data.keys():
        now = datetime.now(UTC)
        rule.last_run_at = max(rule.last_run_at or now, now)  # no back-fill of times that passed while editing
        schedule_rule(rule, now)
    await db.flush()
    return rule_out(rule, agent_name)


@router.delete("/{rule_id}", status_code=204, dependencies=[require_role("member")])
async def delete(rule_id: uuid.UUID, ctx: Ctx, db: Db) -> Response:
    rule, _ = await _get(db, rule_id)
    await db.delete(rule)
    return Response(status_code=204)
