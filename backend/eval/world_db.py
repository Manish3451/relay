"""Building a scenario's world in Postgres, and reading the final state back for the scorer.

    build_world(scenario)  a scratch org (slug "eval-..."): calendar, services, resources, contacts, knowledge
                           base, an agent from the real template, and the bookings / DNC rows the scenario needs
    read_snapshot(...)     bookings, tool runs, turns, scheduled calls and attempts of that org → scoring.Snapshot
    drop_world(org_id)     deletes the scratch org (every row cascades with it)

Everything is written with system_session (server code, like the scheduler); the agent and tools then run under
the org's own RLS-scoped sessions exactly as on a real call.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select, text

from app.agents.templates import spec_for
from app.db.models import (
    Agent,
    AgentVersion,
    Booking,
    CalendarSettings,
    CallAttempt,
    Contact,
    DncNumber,
    KbDocument,
    Org,
    Resource,
    ScheduledCall,
    Service,
    ToolRun,
    Turn,
)
from app.db.session import system_session
from app.kb.index import index_document
from app.schemas.agent_spec import AgentSpec
from eval.scenarios import Persona, Prefill, Scenario
from eval.scoring import BookingView, ScheduledView, Snapshot, ToolView, to_utc
from eval.worlds import CALLING_HOURS, OPEN_HOURS, TODAY, WORLDS, World


@dataclass
class WorldIds:
    org_id: uuid.UUID
    agent_id: uuid.UUID
    spec: AgentSpec
    now: datetime  # the fixed clock, UTC
    contacts: dict[str, uuid.UUID] = field(default_factory=dict)  # phone → contact id
    services: dict[str, uuid.UUID] = field(default_factory=dict)
    resources: dict[str, uuid.UUID] = field(default_factory=dict)
    prefilled: set[uuid.UUID] = field(default_factory=set)


def scenario_now(sc: Scenario) -> datetime:
    return to_utc(TODAY, sc.now_local, WORLDS[sc.world].time_zone)


def _capable(world: World, service: str) -> list[str]:
    return [name for name, does in world.resources if not does or service in does]


async def build_world(sc: Scenario) -> WorldIds:
    world = WORLDS[sc.world]
    template = "reminder" if sc.direction == "outbound" else "booking"
    spec = spec_for(template, world.business)
    spec.transfer_number = world.transfer_number if sc.transfer_number else None
    async with system_session() as s:
        org = Org(name=f"Eval {sc.id}", slug=f"eval-{uuid.uuid4().hex[:12]}", time_zone=world.time_zone)
        s.add(org)
        await s.flush()
        ids = WorldIds(org_id=org.id, agent_id=uuid.uuid4(), spec=spec, now=scenario_now(sc))
        s.add(CalendarSettings(org_id=org.id, time_zone=world.time_zone, business_hours=OPEN_HOURS,
                               calling_hours=CALLING_HOURS, slot_minutes=30, buffer_minutes=0, horizon_days=30,
                               min_notice_minutes=60, holidays=[]))
        for svc in world.services:
            row = Service(org_id=org.id, name=svc.name, duration_minutes=svc.minutes, active=True)
            s.add(row)
            await s.flush()
            ids.services[svc.name] = row.id
        keep = _capable(world, sc.persona.service)[:1] if "one_resource" in sc.tags else None
        for name, does in world.resources:
            row = Resource(org_id=org.id, name=name, kind="person", service_ids=[ids.services[d] for d in does],
                           active=keep is None or name in keep)
            s.add(row)
            await s.flush()
            ids.resources[name] = row.id
        s.add(Agent(id=ids.agent_id, org_id=org.id, name="Front desk", template=template, status="live",
                    draft=spec.model_dump(mode="json"), published_version=1))
        await s.flush()
        s.add(AgentVersion(org_id=org.id, agent_id=ids.agent_id, version=1, spec=spec.model_dump(mode="json"),
                           note="eval"))
        for p in (sc.persona, sc.rival):
            if p is not None and (p.known or sc.direction == "outbound"):
                ids.contacts[p.phone] = await _contact(s, org.id, p, consent=sc.consent)
        if sc.dnc:
            s.add(DncNumber(org_id=org.id, phone_e164=sc.persona.phone, reason="asked not to be called"))
        for fact in world.kb:
            doc = KbDocument(org_id=org.id, title=fact.title, content=fact.text, source="text")
            s.add(doc)
            await s.flush()
            await index_document(s, doc)
        for i, pre in enumerate(sc.prefill):
            await _prefill(s, sc, world, ids, pre, i)
    return ids


async def _contact(s, org_id: uuid.UUID, p: Persona, consent: bool = True) -> uuid.UUID:
    row = Contact(org_id=org_id, name=p.name, phone_e164=p.phone, time_zone=p.time_zone, consent_outbound=consent,
                  tags=[], notes="")
    s.add(row)
    await s.flush()
    return row.id


async def _prefill(s, sc: Scenario, world: World, ids: WorldIds, pre: Prefill, i: int) -> None:
    if pre.phone and pre.phone in ids.contacts:
        contact_id = ids.contacts[pre.phone]
    else:
        filler = Contact(org_id=ids.org_id, name=f"Existing customer {i + 1}", phone_e164=f"+1555199{i:04d}",
                         consent_outbound=False, tags=[], notes="")
        s.add(filler)
        await s.flush()
        contact_id = filler.id
    minutes = next(x.minutes for x in world.services if x.name == pre.service)
    start = to_utc(pre.slot.day, pre.slot.time, world.time_zone)
    end = to_utc(pre.slot.day, pre.until, world.time_zone) if pre.until else start + timedelta(minutes=minutes)
    resources = _capable(world, pre.service)
    for name in resources if pre.fill else resources[:1]:
        b = Booking(org_id=ids.org_id, contact_id=contact_id, resource_id=ids.resources[name],
                    service_id=ids.services[pre.service], starts_at=start, ends_at=end, status="confirmed",
                    sync_status="local", idempotency_key=f"prefill-{uuid.uuid4().hex}", notes="")
        s.add(b)
        await s.flush()
        ids.prefilled.add(b.id)


async def drop_world(org_id: uuid.UUID) -> None:
    async with system_session() as s:
        await s.execute(delete(Org).where(Org.id == org_id))


OVERLAPS = text("""
    select count(*) from bookings a join bookings b
      on a.resource_id = b.resource_id and a.id < b.id
     and a.status <> 'cancelled' and b.status <> 'cancelled'
     and tstzrange(a.starts_at, a.ends_at) && tstzrange(b.starts_at, b.ends_at)
    where a.org_id = :org
""")


async def read_snapshot(sc: Scenario, ids: WorldIds, call_ids: dict[str, uuid.UUID | None],
                        outcomes: dict[str, str | None]) -> Snapshot:
    """The final state. call_ids: "a" (main caller) and optionally "b" (the rival) → their calls.id."""
    world = WORLDS[sc.world]
    tz = ZoneInfo(world.time_zone)
    who = {cid: k for k, cid in call_ids.items() if cid}
    async with system_session() as s:
        contacts = {c.id: c for c in await s.scalars(select(Contact).where(Contact.org_id == ids.org_id))}
        services = {v: k for k, v in ids.services.items()}
        resources = {r.id: r for r in await s.scalars(select(Resource).where(Resource.org_id == ids.org_id))}
        bookings = []
        for b in await s.scalars(select(Booking).where(Booking.org_id == ids.org_id)):
            res = resources[b.resource_id]
            svc = services.get(b.service_id, "?")
            bookings.append(BookingView(
                id=str(b.id), contact_phone=contacts[b.contact_id].phone_e164 if b.contact_id in contacts else "",
                service=svc, resource=res.name, resource_ok=not res.service_ids or b.service_id in res.service_ids,
                starts_local=b.starts_at.astimezone(tz).strftime("%Y-%m-%dT%H:%M"), status=b.status,
                prefilled=b.id in ids.prefilled))
        tools = [ToolView(t.tool, t.state, t.ok, t.error, t.input or {}, t.output or {}, who.get(t.call_id, "a"))
                 for t in await s.scalars(select(ToolRun).where(ToolRun.org_id == ids.org_id)
                                          .order_by(ToolRun.created_at))]
        turns = list(await s.scalars(select(Turn).where(Turn.org_id == ids.org_id)
                                     .order_by(Turn.call_id, Turn.idx)))
        scheduled = [ScheduledView(c.source, c.due_at.astimezone(UTC), c.status, c.last_reason,
                                   contacts[c.contact_id].phone_e164 if c.contact_id in contacts else "")
                     for c in await s.scalars(select(ScheduledCall).where(ScheduledCall.org_id == ids.org_id)
                                              .order_by(ScheduledCall.created_at))]
        attempts = [(a.result, a.reason) for a in await s.scalars(
            select(CallAttempt).where(CallAttempt.org_id == ids.org_id).order_by(CallAttempt.attempt_no))]
        overlaps = int(await s.scalar(OVERLAPS, {"org": ids.org_id}) or 0)
    return Snapshot(
        zone=world.time_zone, outcome=outcomes.get("a"), rival_outcome=outcomes.get("b"), bookings=bookings,
        tools=tools, scheduled=scheduled, attempts=attempts, overlaps=overlaps, now=ids.now,
        agent_lines=[t.text for t in turns if t.speaker == "agent"],
        caller_lines=[t.text for t in turns if t.speaker == "caller"],
        interrupted_turns=sum(1 for t in turns if t.interrupted),
        grounding=[" ".join(" ".join(span) for spans in OPEN_HOURS.values() for span in spans),
                   f"{CALLING_HOURS['start']} {CALLING_HOURS['end']}", ids.spec.greeting, ids.spec.disclosure()],
    )
