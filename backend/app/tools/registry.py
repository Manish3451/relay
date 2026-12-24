"""The list of tools: name, what the model is told, which Pydantic model checks its arguments, which code runs it.

    @tool("book_slot", BookSlotArgs, "Book one of the offered slots.", checked_by="...")
    async def book_slot(env: ToolEnv, args: BookSlotArgs) -> dict: ...

Handlers live in contacts.py, calendar_tools.py, comms.py and flow.py; importing app.tools.executor imports
them all, which fills REGISTRY.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

if TYPE_CHECKING:
    from app.tools.env import ToolEnv

Handler = Callable[["ToolEnv", Any], Awaitable[dict[str, Any]]]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    args: type[BaseModel]
    description: str
    checked_by: str  # what code (not the model) guarantees: shown in the agent builder
    handler: Handler

    def function_schema(self) -> dict[str, Any]:
        """OpenAI-style function tool, which OpenRouter passes on to any model."""
        params = self.args.model_json_schema()
        params.pop("title", None)
        return {"type": "function", "function": {"name": self.name, "description": self.description,
                                                 "parameters": params}}


REGISTRY: dict[str, ToolSpec] = {}


def tool(name: str, args: type[BaseModel], description: str, checked_by: str) -> Callable[[Handler], Handler]:
    def register(handler: Handler) -> Handler:
        if name in REGISTRY:
            raise RuntimeError(f"tool {name} registered twice")
        REGISTRY[name] = ToolSpec(name, args, description, checked_by, handler)
        return handler

    return register
