"""The built-in CRM: contacts, their do-not-call status, CSV import and their history.

Every phone is stored as E.164, so "555 014 2277", "(555) 014-2277" and "+15550142277" are one person,
and the do-not-call check (an exact match) cannot be dodged by formatting.
"""

from __future__ import annotations

import csv
import io
import uuid
from typing import Any

from sqlalchemy import Select, delete, exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, not_found
from app.core.phones import InvalidPhone, normalize_phone
from app.db.models import Contact, DncNumber
from app.repositories.base import get_in_org, page
from app.schemas.directory import ContactCreate, ContactOut, ContactPatch, ImportResult, ImportSkip
from app.schemas.orgs import check_time_zone

TRUE_WORDS = {"1", "true", "yes", "y", "opt-in", "opted in"}


def phone_or_422(raw: str) -> str:
    try:
        return normalize_phone(raw)
    except InvalidPhone as exc:
        raise AppError("invalid_phone", str(exc), status=422) from exc


def _dnc_flag(org_id: uuid.UUID) -> Any:
    return exists().where(DncNumber.org_id == org_id, DncNumber.phone_e164 == Contact.phone_e164).label("dnc")


def to_out(c: Contact, dnc: bool) -> ContactOut:
    return ContactOut(id=c.id, name=c.name, phone_e164=c.phone_e164, email=c.email, time_zone=c.time_zone,
                      consent_outbound=c.consent_outbound, tags=list(c.tags or []), notes=c.notes, dnc=dnc,
                      last_called_at=c.last_called_at, created_at=c.created_at, updated_at=c.updated_at)


def _query(org_id: uuid.UUID) -> Select[Any]:
    return select(Contact, _dnc_flag(org_id)).where(Contact.org_id == org_id)


async def list_contacts(session: AsyncSession, org_id: uuid.UUID, q: str | None, tag: str | None, limit: int,
                        offset: int) -> tuple[list[ContactOut], int]:
    query = _query(org_id).order_by(Contact.name, Contact.created_at)
    if q:
        like = f"%{q.strip()}%"
        digits = "".join(ch for ch in q if ch.isdigit())
        conds = [Contact.name.ilike(like), Contact.email.ilike(like)]
        if digits:
            conds.append(Contact.phone_e164.contains(digits))
        query = query.where(or_(*conds))
    if tag:
        query = query.where(Contact.tags.contains([tag.lower()]))
    rows, total = await page(session, query, limit, offset)
    return [to_out(c, d) for c, d in rows], total


async def get_out(session: AsyncSession, org_id: uuid.UUID, contact_id: uuid.UUID) -> ContactOut:
    row = (await session.execute(_query(org_id).where(Contact.id == contact_id))).first()
    if row is None:
        raise not_found("Contact")
    return to_out(*row)


async def _phone_taken(session: AsyncSession, org_id: uuid.UUID, e164: str, except_id: uuid.UUID | None) -> bool:
    q = select(Contact.id).where(Contact.org_id == org_id, Contact.phone_e164 == e164)
    if except_id:
        q = q.where(Contact.id != except_id)
    return bool(await session.scalar(q))


async def create(session: AsyncSession, org_id: uuid.UUID, body: ContactCreate) -> ContactOut:
    e164 = phone_or_422(body.phone)
    if await _phone_taken(session, org_id, e164, None):
        raise AppError("conflict", "A contact with that phone number already exists.", status=409)
    c = Contact(org_id=org_id, name=body.name, phone_e164=e164, email=body.email, time_zone=body.time_zone,
                consent_outbound=bool(body.consent_outbound), tags=body.tags or [], notes=body.notes or "")
    session.add(c)
    await session.flush()
    return await get_out(session, org_id, c.id)


async def update(session: AsyncSession, org_id: uuid.UUID, contact_id: uuid.UUID, body: ContactPatch) -> ContactOut:
    c = await get_in_org(session, Contact, org_id, contact_id, "Contact")
    fields = body.model_dump(exclude_unset=True)
    if "phone" in fields:
        e164 = phone_or_422(fields.pop("phone"))
        if await _phone_taken(session, org_id, e164, c.id):
            raise AppError("conflict", "A contact with that phone number already exists.", status=409)
        c.phone_e164 = e164
    for key, value in fields.items():
        setattr(c, key, "" if key == "notes" and value is None else value)
    await session.flush()
    await session.refresh(c)
    return await get_out(session, org_id, c.id)


async def delete_contact(session: AsyncSession, org_id: uuid.UUID, contact_id: uuid.UUID) -> None:
    await session.delete(await get_in_org(session, Contact, org_id, contact_id, "Contact"))


async def import_csv(session: AsyncSession, org_id: uuid.UUID, text: str) -> ImportResult:
    """Columns (header row, any order): name, phone, email, time_zone, consent. Existing phones are updated."""
    reader = csv.DictReader(io.StringIO(text.strip()))
    if not reader.fieldnames or "phone" not in [f.strip().lower() for f in reader.fieldnames]:
        raise AppError("invalid", "The CSV needs a header row with at least a 'phone' column.", status=422)
    created = updated = 0
    skipped: list[ImportSkip] = []
    for i, raw in enumerate(reader, start=2):  # row 1 is the header
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        try:
            e164 = normalize_phone(row.get("phone", ""))
        except InvalidPhone as exc:
            skipped.append(ImportSkip(row=i, reason=str(exc)))
            continue
        zone = row.get("time_zone") or None
        if zone:
            try:
                check_time_zone(zone)
            except ValueError as exc:
                skipped.append(ImportSkip(row=i, reason=str(exc)))
                continue
        consent = row.get("consent", "").lower() in TRUE_WORDS
        c = await session.scalar(select(Contact).where(Contact.org_id == org_id, Contact.phone_e164 == e164))
        if c is None:
            session.add(Contact(org_id=org_id, name=row.get("name", ""), phone_e164=e164,
                                email=row.get("email") or None, time_zone=zone, consent_outbound=consent, tags=[]))
            created += 1
        else:
            c.name = row.get("name") or c.name
            c.email = row.get("email") or c.email
            c.time_zone = zone or c.time_zone
            if "consent" in row:
                c.consent_outbound = consent
            updated += 1
        await session.flush()
    return ImportResult(created=created, updated=updated, skipped=skipped)


async def add_dnc(session: AsyncSession, org_id: uuid.UUID, user_id: uuid.UUID | None, phone: str,
                  reason: str) -> DncNumber:
    e164 = phone_or_422(phone)
    row = await session.scalar(select(DncNumber).where(DncNumber.org_id == org_id, DncNumber.phone_e164 == e164))
    if row is None:
        row = DncNumber(org_id=org_id, phone_e164=e164, reason=reason, added_by=user_id)
        session.add(row)
        await session.flush()
        await session.refresh(row)
    return row


async def remove_dnc(session: AsyncSession, org_id: uuid.UUID, dnc_id: uuid.UUID) -> None:
    result = await session.execute(delete(DncNumber).where(DncNumber.id == dnc_id, DncNumber.org_id == org_id))
    if not result.rowcount:  # type: ignore[attr-defined]
        raise not_found("Do-not-call entry")
