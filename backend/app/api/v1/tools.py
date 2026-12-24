"""The tool catalogue, for the agent builder: what each tool does and what code checks it."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from app.api.deps import Ctx
from app.tools.executor import REGISTRY

router = APIRouter(prefix="/v1/tools", tags=["agents"])


@router.get("")
async def list_tools(ctx: Ctx) -> list[dict[str, Any]]:
    return [{"name": t.name, "description": t.description, "checked_by": t.checked_by,
             "args": t.function_schema()["function"]["parameters"]} for t in sorted(REGISTRY.values(),
                                                                                    key=lambda t: t.name)]
