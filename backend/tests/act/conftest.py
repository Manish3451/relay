"""A small business for the actions tests: New York time zone, weekdays 9-5, two technicians, one service,
one contact, one booking agent and one live call. The clock is fixed: Monday 4 Jan 2027, 09:00 in New York."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

import pytest

from app.agents.templates import spec_for
from app.calendar.defaults import default_settings
from app.db.models import Agent, CalendarSettings, Call, Contact, Resource, Service
from app.db.session import org_session
from app.schemas.agent_spec import AgentSpec
from app.tools.contract import ToolContext

NOW = datetime(2027, 1, 4, 14, 0, tzinfo=UTC)  # Monday 09:00 America/New_York
TZ = "America/New_York"


@dataclass
class World:
    org_id: uuid.UUID
    service_id: uuid.UUID
    tech_a: uuid.UUID
    tech_b: uuid.UUID
    contact_id: uuid.UUID
    agent_id: uuid.UUID
    call_id: uuid.UUID
    spec: AgentSpec

    def ctx(self, state: str = "act", contact: bool = True, **kw) -> ToolContext:
        return ToolContext(org_id=self.org_id, call_id=self.call_id, spec=self.spec, state=state,
                           contact_id=self.contact_id if contact else None, caller_number="+15550142277",
                           now=NOW, agent_id=self.agent_id, **kw)


async def build_world(org_id: uuid.UUID) -> World:
    spec = spec_for("booking", "Northfield Home Services")
    spec.transfer_number = "+15550104400"
    async with org_session(org_id) as s:
        s.add(CalendarSettings(org_id=org_id, **default_settings(TZ)))
        service = Service(org_id=org_id, name="Boiler repair", duration_minutes=60)
        a = Resource(org_id=org_id, name="A. Okafor")
        b = Resource(org_id=org_id, name="B. Lindqvist")
        contact = Contact(org_id=org_id, name="Dana Reyes", phone_e164="+15550142277", consent_outbound=True,
                          time_zone=TZ, email="dana@example.com")
        agent = Agent(org_id=org_id, name="Front desk", template="booking", status="live",
                      draft=spec.model_dump(mode="json"))
        s.add_all([service, a, b, contact, agent])
        await s.flush()
        call = Call(org_id=org_id, agent_id=agent.id, direction="inbound", channel="simulated",
                    from_number=contact.phone_e164, contact_id=contact.id)
        s.add(call)
        await s.flush()
        return World(org_id, service.id, a.id, b.id, contact.id, agent.id, call.id, spec)


@pytest.fixture
async def world(org: uuid.UUID) -> World:
    return await build_world(org)
