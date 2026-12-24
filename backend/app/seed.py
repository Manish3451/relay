"""Demo workspace for local use: `uv run python -m app.seed` (safe to run again: it only adds what is missing).

Creates, for the dev user (DEV_USER_EMAIL), an org called "Demo workspace" with:
  - one agent per template, the booking one published and answering a free browser test line
  - three services and two resources on the built-in calendar
  - a few contacts with fictional names and +1 555 numbers (the 555 range is reserved for fiction)
  - one short knowledge base document
No calls, bookings or numbers are invented: those appear only when you make test calls.
"""

from __future__ import annotations

import asyncio
import uuid

from sqlalchemy import select

from app.agents.templates import TEMPLATES, spec_for
from app.auth.dev import dev_user
from app.core.config import get_settings
from app.db.models import Agent, AgentVersion, Contact, KbDocument, Membership, Org, PhoneNumber, Resource, Service
from app.db.session import org_session, system_session
from app.kb.index import index_document
from app.services.orgs import create_org

ORG_NAME = "Demo workspace"
SERVICES = (("General appointment", 30), ("Consultation", 60), ("Repair visit", 90))
RESOURCES = ("Front desk", "Technician A")
CONTACTS = (
    ("Sample Caller One", "+15550100001", True),
    ("Sample Caller Two", "+15550100002", True),
    ("Sample Caller Three", "+15550100003", False),
)
KB_TEXT = """Opening hours

We are open Monday to Friday from 9 am to 5 pm. We are closed on weekends and public holidays.

Visits

A repair visit takes about 90 minutes. A consultation takes one hour and can be done by phone.

Cancellations

Please cancel at least 24 hours before your appointment so someone else can take the slot."""


async def _org_for(user_id: uuid.UUID) -> uuid.UUID | None:
    async with system_session() as s:
        return await s.scalar(select(Org.id).join(Membership, Membership.org_id == Org.id)
                              .where(Membership.user_id == user_id, Org.name == ORG_NAME))


async def seed() -> uuid.UUID:
    user = dev_user(get_settings().dev_user_email)
    org_id = await _org_for(user.id) or (await create_org(user, ORG_NAME, "America/New_York")).id
    async with org_session(org_id) as s:
        have = set(await s.scalars(select(Service.name).where(Service.org_id == org_id)))
        s.add_all(Service(org_id=org_id, name=n, duration_minutes=m) for n, m in SERVICES if n not in have)
        have = set(await s.scalars(select(Resource.name).where(Resource.org_id == org_id)))
        s.add_all(Resource(org_id=org_id, name=n) for n in RESOURCES if n not in have)
        have = set(await s.scalars(select(Contact.phone_e164).where(Contact.org_id == org_id)))
        s.add_all(Contact(org_id=org_id, name=n, phone_e164=p, consent_outbound=c, tags=["sample"])
                  for n, p, c in CONTACTS if p not in have)

        agents = {a.template: a for a in await s.scalars(select(Agent).where(Agent.org_id == org_id))}
        for t in TEMPLATES.values():
            if t.template not in agents:
                agent = Agent(org_id=org_id, name=t.name, template=t.template, status="draft",
                              draft=spec_for(t.template, ORG_NAME).model_dump(mode="json"))
                s.add(agent)
                agents[t.template] = agent
        await s.flush()

        booking = agents["booking"]
        if booking.published_version is None:
            s.add(AgentVersion(org_id=org_id, agent_id=booking.id, version=1, spec=booking.draft, note="seed"))
            booking.published_version, booking.status = 1, "live"
        if not await s.scalar(select(PhoneNumber.id).where(PhoneNumber.org_id == org_id)):
            s.add(PhoneNumber(org_id=org_id, e164=f"+1555{uuid.uuid4().int % 10**7:07d}", label="Browser test line",
                              provider="browser", agent_id=booking.id, status="active"))
        if not await s.scalar(select(KbDocument.id).where(KbDocument.org_id == org_id)):
            doc = KbDocument(org_id=org_id, title="Hours, visits and cancellations", content=KB_TEXT, status="pending")
            s.add(doc)
            await s.flush()
            await index_document(s, doc)
    return org_id


def main() -> None:
    org_id = asyncio.run(seed())
    print(f"Demo workspace ready: org {org_id} (user {get_settings().dev_user_email})")


if __name__ == "__main__":
    main()
