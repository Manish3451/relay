"""Evaluations: run the SIMULATED scenario suite and read its results (docs/CONTRACTS.md, Evaluations)."""

from __future__ import annotations

import uuid
from collections import Counter
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import Ctx, Db, require_role
from app.core.errors import not_found
from app.db.models import EvalResult, EvalRun
from app.evals.service import start_run
from eval.scenarios import FAMILIES, all_scenarios

router = APIRouter(prefix="/v1/evals", tags=["evals"])


class Family(BaseModel):
    family: str
    count: int
    description: str


class ScenarioList(BaseModel):
    families: list[Family]
    total: int


class RunRequest(BaseModel):
    families: list[str] | None = None
    brain: Literal["rules", "openrouter"] = "rules"


class EvalRunOut(BaseModel):
    id: uuid.UUID
    status: str
    brain: str
    scenario_count: int
    passed_count: int
    metrics: dict[str, Any]
    started_at: datetime
    finished_at: datetime | None


class ResultOut(BaseModel):
    scenario_id: str
    family: str
    passed: bool
    failure_reason: str | None
    metrics: dict[str, Any]


class ResultDetail(ResultOut):
    transcript: list[dict[str, Any]] = Field(default_factory=list)


class EvalRunDetail(EvalRunOut):
    results: list[ResultOut]


def _run_out(run: EvalRun) -> EvalRunOut:
    return EvalRunOut(id=run.id, status=run.status, brain=run.brain, scenario_count=run.scenario_count,
                      passed_count=run.passed_count, metrics=run.metrics or {}, started_at=run.started_at,
                      finished_at=run.finished_at)


def _result_out(r: EvalResult) -> ResultOut:
    return ResultOut(scenario_id=r.scenario_id, family=r.family, passed=r.passed, failure_reason=r.failure_reason,
                     metrics=r.metrics or {})


@router.get("/scenarios", response_model=ScenarioList)
async def scenarios(_: Ctx) -> ScenarioList:
    counts = Counter(s.family for s in all_scenarios())
    families = [Family(family=f, count=counts[f], description=d) for f, d in FAMILIES.items()]
    return ScenarioList(families=families, total=sum(counts.values()))


@router.post("/run", response_model=EvalRunOut, status_code=202, dependencies=[require_role("member")])
async def run(body: RunRequest, ctx: Ctx) -> EvalRunOut:
    return _run_out(await start_run(ctx.org_id, body.families, body.brain))


@router.get("", response_model=list[EvalRunOut])
async def runs(db: Db) -> list[EvalRunOut]:
    rows = await db.scalars(select(EvalRun).order_by(EvalRun.started_at.desc()).limit(50))
    return [_run_out(r) for r in rows]


@router.get("/{run_id}", response_model=EvalRunDetail)
async def run_detail(run_id: uuid.UUID, db: Db) -> EvalRunDetail:
    run = await db.get(EvalRun, run_id)
    if run is None:
        raise not_found("Evaluation run")
    rows = await db.scalars(select(EvalResult).where(EvalResult.run_id == run_id)
                            .order_by(EvalResult.passed, EvalResult.scenario_id))
    return EvalRunDetail(**_run_out(run).model_dump(), results=[_result_out(r) for r in rows])


@router.get("/{run_id}/results/{scenario_id}", response_model=ResultDetail)
async def result_detail(run_id: uuid.UUID, scenario_id: str, db: Db) -> ResultDetail:
    r = await db.scalar(select(EvalResult).where(EvalResult.run_id == run_id, EvalResult.scenario_id == scenario_id))
    if r is None:
        raise not_found("Scenario result")
    return ResultDetail(**_result_out(r).model_dump(), transcript=r.transcript or [])
