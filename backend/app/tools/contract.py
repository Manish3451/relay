"""The shape every tool call goes through. The orchestrator and the eval harness only ever see this file.

    orchestrator ── ToolCall(name, args) ──► ToolExecutor.run(ctx, call)
                                                │ 1. is `name` allowed in ctx.state? (else error="not_allowed")
                                                │ 2. validate args against the tool's Pydantic model
                                                │ 3. code fills ids + idempotency keys (never the model)
                                                │ 4. run it; the database checks the action (no double booking)
                                                └ 5. write one tool_runs row, return ToolResult
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.schemas.agent_spec import AgentSpec


@dataclass
class ToolContext:
    org_id: uuid.UUID
    call_id: uuid.UUID | None  # None only in unit tests of a single tool
    spec: AgentSpec
    state: str
    turn_idx: int | None = None
    contact_id: uuid.UUID | None = None  # set once find_contact / create_contact succeeds
    caller_number: str | None = None  # E.164 from telephony (inbound) or the dialled contact (outbound)
    now: Any = None  # datetime; injectable so evals and tests run on a fixed clock
    memory: dict[str, Any] = field(default_factory=dict)  # tool results the next tools may need (slot ids, ...)
    agent_id: uuid.UUID | None = None  # the agent on the call (schedule_callback needs it; else read from calls)


@dataclass(frozen=True)
class ToolCall:
    name: str
    args: dict[str, Any]


@dataclass(frozen=True)
class ToolResult:
    ok: bool
    data: dict[str, Any]  # what the agent may say; for errors {"error": code, "message": text}
    ms: int = 0
    error: str | None = None  # machine code: not_allowed | invalid_args | slot_taken | not_found | unavailable | ...


class ToolExecutor(Protocol):
    async def run(self, ctx: ToolContext, call: ToolCall) -> ToolResult: ...

    def schemas(self, names: set[str]) -> list[dict[str, Any]]:
        """OpenAI-style function schemas for these tools (for the LLM brain)."""
        ...
