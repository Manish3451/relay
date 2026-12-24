"""DbToolExecutor: the one door every tool call goes through (the contract is in contract.py).

    run(ctx, ToolCall("book_slot", {"slot_id": "..."}))
      1. allowed in ctx.state?             no  → error not_allowed   (the flow, not the model, decides)
      2. arguments valid (Pydantic)?       no  → error invalid_args  (with the field errors)
      3. handler runs in ONE org transaction (RLS on); the database checks the action
           AppError → its code (slot_taken, invalid_phone, no_contact, ...); calendar down → unavailable
      4. after the commit: calendar push, webhook delivery
      5. one tool_runs row, success or not, in its own transaction (a failed booking is still in the log)

The model only ever sees ToolResult.data: what it may say. Codes in ToolResult.error are for the orchestrator
(e.g. "unavailable" → hand over to a person).
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError

from app.calendar.port import CalendarPort, CalendarUnavailable
from app.calendar.provider import get_calendar
from app.calendar.service import CalendarService
from app.core.errors import AppError
from app.core.phones import InvalidPhone
from app.db.models import ToolRun
from app.db.session import org_session
from app.messaging.port import MessagingPort
from app.messaging.service import get_messenger
from app.tools import calendar_tools, comms, contacts, flow  # noqa: F401  (registers the tools)
from app.tools.contract import ToolCall, ToolContext, ToolResult
from app.tools.env import ToolEnv
from app.tools.registry import REGISTRY

log = logging.getLogger(__name__)


def _error(code: str, message: str, **extra: Any) -> ToolResult:
    return ToolResult(ok=False, data={"error": code, "message": message, **extra}, error=code)


class DbToolExecutor:
    def __init__(self, calendar: CalendarPort | None = None, messenger: MessagingPort | None = None):
        self._calendar = calendar
        self._messenger = messenger

    @property
    def calendar(self) -> CalendarPort:
        return self._calendar or get_calendar()

    @property
    def messenger(self) -> MessagingPort:
        return self._messenger or get_messenger()

    def schemas(self, names: set[str]) -> list[dict[str, Any]]:
        return [REGISTRY[n].function_schema() for n in sorted(names) if n in REGISTRY]

    async def run(self, ctx: ToolContext, call: ToolCall) -> ToolResult:
        started = time.perf_counter()
        now = ctx.now or datetime.now(UTC)
        result, key = await self._run(ctx, call, now)
        ms = int((time.perf_counter() - started) * 1000)
        result = ToolResult(ok=result.ok, data=result.data, ms=ms, error=result.error)
        await self._log(ctx, call, result, key)
        return result

    async def _run(self, ctx: ToolContext, call: ToolCall, now: datetime) -> tuple[ToolResult, str | None]:
        spec = REGISTRY.get(call.name)
        if spec is None or call.name not in ctx.spec.flow.tools_for(ctx.state):
            return _error("not_allowed", f"{call.name} cannot be used in the {ctx.state} step."), None
        try:
            args = spec.args.model_validate(call.args or {})
        except ValidationError as exc:
            fields = {".".join(str(p) for p in e["loc"]) or "args": e["msg"] for e in exc.errors()}
            return _error("invalid_args", "Some arguments are not valid.", fields=fields), None
        env: ToolEnv | None = None
        try:
            async with org_session(ctx.org_id) as session:
                env = ToolEnv(session, ctx, CalendarService(session, ctx.org_id, self.calendar), self.messenger, now)
                data = await spec.handler(env, args)
        except AppError as exc:
            return _error(exc.code, exc.message, **(exc.fields or {})), env.idempotency_key if env else None
        except InvalidPhone as exc:
            return _error("invalid_phone", f"That is not a full phone number ({exc}). Ask for it again."), None
        except CalendarUnavailable:
            return _error("unavailable", "The calendar is not answering. Offer to transfer or take a message."), None
        except Exception:
            log.exception("tool %s crashed", call.name)
            return _error("internal", "Something went wrong with that action."), env.idempotency_key if env else None
        for hook in env.after_commit:
            try:
                await hook()
            except Exception:  # pushes and webhooks are retried by the scheduler tick
                log.exception("after-commit step of %s failed", call.name)
        return ToolResult(ok=True, data=data), env.idempotency_key

    async def _log(self, ctx: ToolContext, call: ToolCall, result: ToolResult, key: str | None) -> None:
        try:
            async with org_session(ctx.org_id) as session:
                session.add(ToolRun(org_id=ctx.org_id, call_id=ctx.call_id, turn_idx=ctx.turn_idx, tool=call.name,
                                    state=ctx.state, input=_jsonable(call.args), output=_jsonable(result.data),
                                    ok=result.ok, error=result.error, ms=result.ms, idempotency_key=key))
        except Exception:  # the log must never break the call
            log.exception("could not write tool_runs for %s", call.name)


def _jsonable(value: Any) -> Any:
    import json

    return json.loads(json.dumps(value, default=str))
