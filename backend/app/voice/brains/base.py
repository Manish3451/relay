"""The Brain port: whatever does the thinking (rules or a language model) sees a BrainView and returns a Decision.

    orchestrator ── BrainView(state, allowed tools, the caller's words, last tool results, ...) ──► brain.decide()
                 ◄── Decision(say, tool_calls, next_state, end, understood) ──────────────────────
    The orchestrator then CHECKS the decision: unknown states and tools outside the state are refused, a reply
    that names a time no tool returned is not spoken, an outcome outside the agent's list is not accepted.

A brain is called in STEPS within one caller turn: step 0 sees the caller's words; if it asks for tools, the next
step sees their results (and no words), until a step says something. That is the usual "tool loop" of LLM agents,
and the rule brain follows the same loop so the two can be swapped and compared fairly by the eval.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from app.schemas.agent_spec import AgentSpec
from app.tools.contract import ToolCall, ToolResult


@dataclass(frozen=True)
class ToolEvent:
    """One tool call the brain asked for, and what came of it (refused calls included)."""

    name: str
    args: dict[str, Any]
    result: ToolResult
    state: str


@dataclass
class Message:
    """One line of the conversation as the brain sees it."""

    role: str  # "agent" | "caller" | "tool"
    text: str
    tool: ToolEvent | None = None


@dataclass
class BrainView:
    spec: AgentSpec
    state: str
    allowed: set[str]
    state_for: Callable[[str], str | None]  # the flow state that allows this tool (None = no state allows it)
    user_text: str | None  # the caller's words: set on step 0 of a turn only
    results: list[ToolEvent]  # the previous step's tool results (empty on step 0)
    history: list[Message]
    scratch: dict[str, Any]  # the brain's own memory for this call (the orchestrator never reads it)
    now: datetime  # aware, UTC
    tz: ZoneInfo  # the business's time zone: "Thursday" and "4:30" are read in it
    services: list[str]
    direction: str = "inbound"
    purpose: str = ""
    contact_id: uuid.UUID | None = None
    caller_number: str | None = None
    tool_schemas: Callable[[set[str]], list[dict[str, Any]]] = field(default=lambda names: [])
    step: int = 0
    starting: bool = False  # True for the call's opening line (after the disclosure)


@dataclass
class Decision:
    say: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    next_state: str | None = None
    end: str | None = None  # an outcome: say `say`, then hang up
    understood: bool = True  # False = the caller's words gave nothing usable (counts toward handover)


class Brain(Protocol):
    name: str

    async def decide(self, view: BrainView) -> Decision: ...

    def interrupted(self, scratch: dict[str, Any], heard: str) -> None:
        """The caller cut the last reply short; only `heard` of it reached them."""
        ...
