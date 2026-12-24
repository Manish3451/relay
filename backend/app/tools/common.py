"""Helpers several tools share: raise a webhook event after commit, and find "the caller's booking"."""

from __future__ import annotations

import uuid
from typing import Any

from app.core.errors import AppError
from app.db.models import Booking
from app.tools.env import ToolEnv
from app.webhooks.sender import kick, send_event


async def _deliver_now() -> None:
    kick()


async def emit(env: ToolEnv, event: str, data: dict[str, Any]) -> None:
    """Queue a webhook event in this transaction; deliver it as soon as the transaction is saved."""
    if await send_event(env.session, env.ctx.org_id, event, data, env.now):
        env.later(_deliver_now)


async def target_booking(env: ToolEnv, booking_id: uuid.UUID | None) -> Booking:
    """The booking a tool should act on: the one named, else the one made on this call, else the caller's only
    upcoming one. Always the caller's own: anyone else's booking looks like a missing one."""
    contact = await env.contact()
    if booking_id:
        return await env.calendar.get_booking(booking_id, contact.id)
    remembered = env.ctx.memory.get("booking_id")
    if remembered:
        return await env.calendar.get_booking(uuid.UUID(str(remembered)), contact.id)
    upcoming = await env.calendar.upcoming(contact.id, env.now)
    if len(upcoming) == 1:
        return upcoming[0]
    if not upcoming:
        raise AppError("not_found", "The caller has no upcoming booking.", status=404)
    raise AppError("ambiguous", "The caller has several bookings: ask which one.", status=409,
                   fields={"bookings": [str(b.id) for b in upcoming]})
