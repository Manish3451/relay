"""Run one scheduler tick now ("Run now" on the Scheduled calls page; in production a Modal cron does this)."""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter

from app.api.deps import Ctx, require_role
from app.scheduler.worker import run_tick

router = APIRouter(prefix="/v1/scheduler", tags=["outbound"])


@router.post("/tick", dependencies=[require_role("admin")])
async def tick(ctx: Ctx) -> dict[str, int]:
    """Only this org's rings and calls are processed, so one business cannot trigger another's dials."""
    return asdict(await run_tick(org_id=ctx.org_id))
