"""Putting one call together from the database, and taking it apart at the end.

    CallSpec (what the token / Twilio says: org, agent, version, direction, contact, ...)
        │ load_agent()   the frozen spec of the published version (or the draft, for a test call)
        │ org_tz(), services()
        ▼
    build_conversation() ── Conversation(spec, DbToolExecutor, brain, DbRecorder, ToolContext) ──► session.py
        ...
    finish_call()  after hang-up: post-call actions (app/postcall) and, for outbound tries, the scheduler's result
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.core.config import Settings
from app.core.errors import AppError, not_found
from app.db.models import Agent, AgentVersion, CalendarSettings, Org, Service
from app.db.session import system_session
from app.schemas.agent_spec import AgentSpec
from app.tools.contract import ToolContext, ToolExecutor
from app.voice.brains.factory import build_brain
from app.voice.orchestrator import Conversation, utc_now
from app.voice.recorder import DbRecorder

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class CallSpec:
    """Everything needed to start the conversation of one call. Signed into the WebSocket token."""

    org_id: uuid.UUID
    call_id: uuid.UUID
    agent_id: uuid.UUID
    agent_version: int | None  # None = the draft (test calls)
    direction: str = "inbound"
    channel: str = "browser"
    contact_id: uuid.UUID | None = None
    caller_number: str | None = None
    purpose: str = ""
    attempt_id: uuid.UUID | None = None  # outbound: the call_attempts row this call answers

    def to_claims(self) -> dict[str, object]:
        return {k: (str(v) if isinstance(v, uuid.UUID) else v) for k, v in self.__dict__.items()}

    @staticmethod
    def from_claims(c: dict[str, object]) -> CallSpec:
        def uid(key: str) -> uuid.UUID | None:
            value = c.get(key)
            return uuid.UUID(str(value)) if value else None

        version = c.get("agent_version")
        return CallSpec(org_id=uid("org_id"), call_id=uid("call_id"), agent_id=uid("agent_id"),  # type: ignore[arg-type]
                        agent_version=int(str(version)) if version is not None else None,
                        direction=str(c.get("direction") or "inbound"), channel=str(c.get("channel") or "browser"),
                        contact_id=uid("contact_id"), caller_number=(str(c["caller_number"]) if c.get("caller_number")
                                                                     else None),
                        purpose=str(c.get("purpose") or ""), attempt_id=uid("attempt_id"))


async def load_agent(org_id: uuid.UUID, agent_id: uuid.UUID, use_draft: bool) -> tuple[AgentSpec, int | None]:
    """The spec a call runs: the agent's published version, or its draft for a test call (or if never published)."""
    async with system_session() as s:
        agent = await s.get(Agent, agent_id)
        if agent is None or agent.org_id != org_id:
            raise not_found("agent")
        if not use_draft and agent.published_version is not None:
            row = await s.scalar(select(AgentVersion).where(AgentVersion.agent_id == agent_id,
                                                            AgentVersion.version == agent.published_version))
            if row is not None:
                return AgentSpec.model_validate(row.spec), row.version
        return AgentSpec.model_validate(agent.draft), None


async def load_version(org_id: uuid.UUID, agent_id: uuid.UUID, version: int | None) -> AgentSpec:
    if version is None:
        return (await load_agent(org_id, agent_id, use_draft=True))[0]
    async with system_session() as s:
        row = await s.scalar(select(AgentVersion).where(AgentVersion.org_id == org_id,
                                                        AgentVersion.agent_id == agent_id,
                                                        AgentVersion.version == version))
        if row is None:
            raise not_found("agent version")
        return AgentSpec.model_validate(row.spec)


async def org_tz(org_id: uuid.UUID) -> ZoneInfo:
    async with system_session() as s:
        cal = await s.get(CalendarSettings, org_id)
        if cal is not None:
            return ZoneInfo(cal.time_zone)
        org = await s.get(Org, org_id)
        return ZoneInfo(org.time_zone if org else "UTC")


async def services(org_id: uuid.UUID) -> list[str]:
    async with system_session() as s:
        return list(await s.scalars(select(Service.name).where(Service.org_id == org_id, Service.active.is_(True))
                                    .order_by(Service.created_at)))


async def build_conversation(call: CallSpec, settings: Settings, tools: ToolExecutor | None = None) -> Conversation:
    spec = await load_version(call.org_id, call.agent_id, call.agent_version)
    if tools is None:
        from app.tools.executor import DbToolExecutor  # the actions side's tool layer

        tools = DbToolExecutor()
    ctx = ToolContext(org_id=call.org_id, call_id=call.call_id, spec=spec, state=spec.flow.states[0].name,
                      contact_id=call.contact_id, caller_number=call.caller_number, agent_id=call.agent_id)
    return Conversation(spec=spec, tools=tools, brain=build_brain(settings, spec), ctx=ctx,
                        tz=await org_tz(call.org_id), services=await services(call.org_id),
                        recorder=DbRecorder(call.org_id, call.call_id), clock=utc_now,
                        direction=call.direction, purpose=call.purpose)


async def finish_call(call: CallSpec, outcome: str | None) -> None:
    """After hang-up. Each step is separate: one failing never stops the next (both are retried elsewhere)."""
    from app.postcall.extract import run_extraction
    from app.postcall.service import run_post_call
    from app.scheduler.outcomes import record_outbound_result

    if call.attempt_id is not None:
        try:
            await record_outbound_result(call.attempt_id, call.call_id, outcome)
        except AppError as exc:
            log.warning("outbound result for attempt %s not recorded: %s", call.attempt_id, exc.message)
    try:
        await run_post_call(call.org_id, call.call_id)
    except Exception:  # post-call is idempotent; a failure is logged and the call itself stays saved
        log.exception("post-call actions failed for call %s", call.call_id)
    try:  # the call → JSON, after the free steps so a slow model never holds them up
        await run_extraction(call.org_id, call.call_id)
    except Exception:  # noqa: BLE001 - logged; the call and its summary are already saved
        log.exception("extraction failed for call %s", call.call_id)
