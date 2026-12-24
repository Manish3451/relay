"""Phone numbers and which agent answers them.

A "browser" line is free: a made-up +1 555 number that only exists inside Relay, so the agent can be called
from the dashboard. A Twilio number costs money, so it is refused unless Twilio is configured; even then we only
attach a number the business already owns (this API never buys one).
"""

from __future__ import annotations

import secrets
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.phones import InvalidPhone, normalize_phone
from app.db.models import Agent, PhoneNumber
from app.repositories.base import get_in_org
from app.schemas.directory import NumberCreate, NumberPatch, PhoneNumberOut


def twilio_configured() -> bool:
    s = get_settings()
    return s.telephony_provider == "twilio" and bool(s.twilio_account_sid and s.twilio_auth_token)


async def _out(session: AsyncSession, n: PhoneNumber) -> PhoneNumberOut:
    name = await session.scalar(select(Agent.name).where(Agent.id == n.agent_id)) if n.agent_id else None
    return PhoneNumberOut(id=n.id, e164=n.e164, label=n.label, provider=n.provider, agent_id=n.agent_id,
                          agent_name=name, status=n.status, created_at=n.created_at)


async def list_numbers(session: AsyncSession, org_id: uuid.UUID) -> list[PhoneNumberOut]:
    rows = (await session.execute(select(PhoneNumber, Agent.name).outerjoin(Agent, Agent.id == PhoneNumber.agent_id)
                                  .where(PhoneNumber.org_id == org_id).order_by(PhoneNumber.created_at))).all()
    return [PhoneNumberOut(id=n.id, e164=n.e164, label=n.label, provider=n.provider, agent_id=n.agent_id,
                           agent_name=name, status=n.status, created_at=n.created_at) for n, name in rows]


async def _free_browser_number(session: AsyncSession) -> str:
    while True:  # 10 million possibilities: a clash is rare, so just draw again
        e164 = f"+1555{secrets.randbelow(10_000_000):07d}"
        if not await session.scalar(select(PhoneNumber.id).where(PhoneNumber.e164 == e164)):
            return e164


async def create(session: AsyncSession, org_id: uuid.UUID, body: NumberCreate) -> PhoneNumberOut:
    if body.agent_id:
        await get_in_org(session, Agent, org_id, body.agent_id, "Agent")
    if body.provider == "twilio":
        if not twilio_configured():
            raise AppError("paid_provider_off", "Twilio numbers need TELEPHONY_PROVIDER=twilio and Twilio keys.",
                           status=409)
        if not body.e164:
            raise AppError("invalid", "Give the Twilio number you already own (e164).", status=422)
        try:
            e164 = normalize_phone(body.e164)
        except InvalidPhone as exc:
            raise AppError("invalid_phone", str(exc), status=422) from exc
        if await session.scalar(select(PhoneNumber.id).where(PhoneNumber.e164 == e164)):
            raise AppError("conflict", "That number is already attached.", status=409)
    else:
        e164 = await _free_browser_number(session)
    n = PhoneNumber(org_id=org_id, e164=e164, label=body.label or "Browser test line", provider=body.provider,
                    agent_id=body.agent_id, status="active")
    session.add(n)
    await session.flush()
    await session.refresh(n)
    return await _out(session, n)


async def update(session: AsyncSession, org_id: uuid.UUID, number_id: uuid.UUID, body: NumberPatch) -> PhoneNumberOut:
    n = await get_in_org(session, PhoneNumber, org_id, number_id, "Number")
    fields = body.model_dump(exclude_unset=True)
    if fields.get("agent_id"):
        await get_in_org(session, Agent, org_id, fields["agent_id"], "Agent")
    for key, value in fields.items():
        setattr(n, key, value)
    await session.flush()
    return await _out(session, n)


async def delete(session: AsyncSession, org_id: uuid.UUID, number_id: uuid.UUID) -> None:
    await session.delete(await get_in_org(session, PhoneNumber, org_id, number_id, "Number"))
