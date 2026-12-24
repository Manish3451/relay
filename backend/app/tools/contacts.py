"""Contact tools: find, create, update. Phones are stored only as E.164, and half a number is refused, so the
agent has to ask again ("could you give me the last four digits again?") instead of saving a number nobody can call."""

from __future__ import annotations

from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select

from app.core.errors import AppError
from app.db.models import Contact, Resource, Service
from app.tools.env import ToolEnv
from app.tools.registry import tool
from app.tools.views import booking_view, contact_view


class FindContactArgs(BaseModel):
    phone: str | None = Field(default=None, description="The caller's phone number; empty = the number they called from")


class CreateContactArgs(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    phone: str | None = Field(default=None, description="Full phone number; empty = the number they called from")
    email: EmailStr | None = None


class UpdateContactArgs(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    email: EmailStr | None = None
    time_zone: str | None = Field(default=None, description="IANA zone, e.g. America/Chicago")
    consent_outbound: bool | None = Field(default=None, description="True only if the caller clearly agreed")


def _caller_phone(env: ToolEnv, given: str | None) -> str:
    raw = given or env.ctx.caller_number
    if not raw:
        raise AppError("invalid_phone", "I need the caller's full phone number.", status=422)
    return env.phone(raw)


async def _upcoming(env: ToolEnv, contact: Contact) -> list[dict[str, Any]]:
    tz = await env.tz()
    out = []
    for b in await env.calendar.upcoming(contact.id, env.now):
        service = await env.session.get(Service, b.service_id)
        resource = await env.session.get(Resource, b.resource_id)
        out.append(booking_view(b, tz, service.name if service else "", resource.name if resource else ""))
    return out


@tool("find_contact", FindContactArgs, "Look up the caller by phone number.",
      checked_by="phone normalised to E.164; a half number is refused")
async def find_contact(env: ToolEnv, args: FindContactArgs) -> dict[str, Any]:
    phone = _caller_phone(env, args.phone)
    contact = await env.session.scalar(select(Contact).where(Contact.phone_e164 == phone))
    if contact is None:
        return {"found": False, "phone": phone}
    env.ctx.contact_id = contact.id
    return {"found": True, **contact_view(contact), "upcoming_bookings": await _upcoming(env, contact)}


@tool("create_contact", CreateContactArgs, "Save a new caller (name and full phone number).",
      checked_by="phone normalised to E.164; one contact per number (an existing one is reused)")
async def create_contact(env: ToolEnv, args: CreateContactArgs) -> dict[str, Any]:
    phone = _caller_phone(env, args.phone)
    contact = await env.session.scalar(select(Contact).where(Contact.phone_e164 == phone))
    created = contact is None
    if contact is None:
        contact = Contact(org_id=env.ctx.org_id, name=args.name.strip(), phone_e164=phone,
                          email=str(args.email) if args.email else None, tags=[], notes="")
        env.session.add(contact)
        await env.session.flush()
    elif not contact.name:
        contact.name = args.name.strip()
    env.ctx.contact_id = contact.id
    return {"created": created, **contact_view(contact)}


@tool("update_contact", UpdateContactArgs, "Correct the caller's name, email, time zone or calling consent.",
      checked_by="only the caller's own contact; time zone must be a real IANA zone")
async def update_contact(env: ToolEnv, args: UpdateContactArgs) -> dict[str, Any]:
    contact = await env.contact()
    if args.time_zone:
        try:
            ZoneInfo(args.time_zone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise AppError("invalid", f"Unknown time zone {args.time_zone}.", status=422) from exc
        contact.time_zone = args.time_zone
    if args.name:
        contact.name = args.name.strip()
    if args.email:
        contact.email = str(args.email)
    if args.consent_outbound is not None:
        contact.consent_outbound = args.consent_outbound
    return {"updated": True, **contact_view(contact)}
