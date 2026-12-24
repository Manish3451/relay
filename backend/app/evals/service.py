"""Running the SIMULATED scenario suite from the dashboard (POST /v1/evals/run).

    POST /v1/evals/run ─► start_run(): one eval_runs row (status running) ─► background task
                                                                              │ eval/harness.py: each scenario on
                                                                              │ its own scratch org, then deleted
                                                                              ▼
                          eval_results rows (one per scenario, under the REQUESTING org) ─► metrics, status done

The scenarios never touch the requesting org's own calls or bookings: only the results are written there.
One run at a time per app copy (a run uses the database hard for about a minute).
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.models import EvalResult, EvalRun
from app.db.session import org_session
from eval.harness import ScenarioRun, run_suite
from eval.scenarios import FAMILIES, all_scenarios

log = logging.getLogger(__name__)
_tasks: set[asyncio.Task[None]] = set()  # strong references, so a running eval is not garbage-collected
_lock = asyncio.Lock()


def paid_brain_allowed() -> bool:
    """An LLM-brain run costs money: only with LLM_PROVIDER=openrouter and a key (the dashboard never forces it)."""
    s = get_settings()
    return s.llm_provider == "openrouter" and s.llm_api_key is not None


def _dashboard_scenarios(families: list[str] | None):
    """Every family. The scheduler families tick only their own scratch org (run_tick(org_id=...)), so they are
    safe on the shared database too."""
    return all_scenarios(families)


async def start_run(org_id: uuid.UUID, families: list[str] | None, brain: str) -> EvalRun:
    unknown = sorted(set(families or []) - set(FAMILIES))
    if unknown:
        raise AppError("invalid", f"Unknown scenario families: {', '.join(unknown)}", status=422)
    if brain != "rules":
        if not paid_brain_allowed():
            raise AppError("paid_provider_off", "The LLM brain needs LLM_PROVIDER=openrouter and a key.", status=409)
        raise AppError("paid_provider_off", "LLM-brain evaluations are not enabled in this version.", status=409)
    if _lock.locked():
        raise AppError("conflict", "An evaluation is already running. Try again when it has finished.", status=409)
    scenarios = _dashboard_scenarios(families)
    async with org_session(org_id) as s:
        run = EvalRun(org_id=org_id, status="running", brain=brain, scenario_count=len(scenarios),
                      passed_count=0, metrics={})
        s.add(run)
        await s.flush()
    task = asyncio.create_task(_execute(run.id, org_id, families, brain))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return run


async def wait_all() -> None:
    """Wait for every running eval (tests, shutdown)."""
    while _tasks:
        await asyncio.gather(*list(_tasks), return_exceptions=True)


async def _execute(run_id: uuid.UUID, org_id: uuid.UUID, families: list[str] | None, brain: str) -> None:
    async with _lock:
        passed = 0

        async def save(result: ScenarioRun) -> None:
            nonlocal passed
            passed += int(result.score.passed)
            async with org_session(org_id) as s:
                s.add(EvalResult(org_id=org_id, run_id=run_id, scenario_id=result.scenario.id,
                                 family=result.scenario.family, passed=result.score.passed,
                                 metrics={"checks": result.score.checks, "hallucinations": result.score.hallucinations},
                                 failure_reason="; ".join(result.score.reasons) or None,
                                 transcript=result.transcript))
                run = await s.get(EvalRun, run_id)
                if run is not None:
                    run.passed_count = passed

        try:
            suite = await run_suite(_dashboard_scenarios(families), brain=brain, on_result=save)
            status, metrics = "done", suite.metrics
        except Exception:  # noqa: BLE001 - a crashed run must end as "failed", not stay "running" forever
            log.exception("eval run %s failed", run_id)
            status, metrics = "failed", {}
        async with org_session(org_id) as s:
            run = await s.get(EvalRun, run_id)
            if run is not None:
                run.status, run.metrics, run.finished_at = status, metrics, datetime.now(UTC)

