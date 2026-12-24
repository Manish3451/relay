"""The rules Postgres itself enforces (migration 0002): no double booking, one booking per key, org isolation."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db.models import Booking, Contact, Org, Resource, Service
from app.db.session import org_session, system_session


async def _setup(org_id: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    async with org_session(org_id) as s:
        c = Contact(org_id=org_id, name="Dana", phone_e164="+15550142277")
        r = Resource(org_id=org_id, name="Tech 1")
        sv = Service(org_id=org_id, name="Repair", duration_minutes=60)
        s.add_all([c, r, sv])
        await s.flush()
        return c.id, r.id, sv.id


def _booking(org_id, ids, start, key) -> Booking:
    c, r, sv = ids
    return Booking(org_id=org_id, contact_id=c, resource_id=r, service_id=sv, starts_at=start,
                   ends_at=start + timedelta(hours=1), idempotency_key=key)


async def test_overlapping_bookings_are_refused(org: uuid.UUID) -> None:
    ids = await _setup(org)
    start = datetime(2027, 1, 5, 15, tzinfo=UTC)
    async with org_session(org) as s:
        s.add(_booking(org, ids, start, "k1"))
    with pytest.raises(IntegrityError, match="no_overlap"):
        async with org_session(org) as s:
            s.add(_booking(org, ids, start + timedelta(minutes=30), "k2"))


async def test_same_idempotency_key_is_refused(org: uuid.UUID) -> None:
    ids = await _setup(org)
    start = datetime(2027, 1, 5, 15, tzinfo=UTC)
    async with org_session(org) as s:
        s.add(_booking(org, ids, start, "same"))
    with pytest.raises(IntegrityError, match="one_per_key"):
        async with org_session(org) as s:
            s.add(_booking(org, ids, start + timedelta(days=1), "same"))


async def test_cancelled_booking_frees_the_slot(org: uuid.UUID) -> None:
    ids = await _setup(org)
    start = datetime(2027, 1, 5, 15, tzinfo=UTC)
    async with org_session(org) as s:
        b = _booking(org, ids, start, "a")
        s.add(b)
    async with org_session(org) as s:
        (await s.get(Booking, b.id)).status = "cancelled"
    async with org_session(org) as s:
        s.add(_booking(org, ids, start, "b"))


async def test_one_org_cannot_see_another(org: uuid.UUID) -> None:
    async with system_session() as s:
        other = Org(name="Other", slug="other", time_zone="UTC")
        s.add(other)
        await s.flush()
        s.add(Contact(org_id=other.id, name="Secret", phone_e164="+15550000001"))
    await _setup(org)
    async with org_session(org) as s:
        names = (await s.scalars(select(Contact.name))).all()
        orgs = (await s.scalars(select(Org.slug))).all()
    assert names == ["Dana"]
    assert orgs == [o for o in orgs if o != "other"] and len(orgs) == 1


async def test_rls_refuses_writing_into_another_org(org: uuid.UUID) -> None:
    async with system_session() as s:
        other = Org(name="Other", slug="other2", time_zone="UTC")
        s.add(other)
        await s.flush()
        other_id = other.id
    with pytest.raises(Exception, match="row-level security"):
        async with org_session(org) as s:
            s.add(Contact(org_id=other_id, name="Sneaky", phone_e164="+15550000002"))
