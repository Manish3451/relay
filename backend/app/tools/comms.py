"""Telling people things: a confirmation text or email, a webhook to the business, a message for the team."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.calendar.hours import spoken_label
from app.core.errors import AppError
from app.db.models import Booking, Message, Service
from app.messaging.service import send_message
from app.tools.common import emit, target_booking
from app.tools.env import ToolEnv
from app.tools.registry import tool
from app.webhooks.sender import EVENTS


class SendConfirmationArgs(BaseModel):
    booking_id: uuid.UUID | None = Field(default=None, description="Empty = the booking made on this call")
    channel: Literal["sms", "email"] | None = Field(default=None, description="Empty = the agent's setting")


class SendWebhookArgs(BaseModel):
    event: Literal[tuple(e for e in EVENTS if e != "ping")]  # type: ignore[valid-type]
    data: dict[str, Any] = Field(default_factory=dict)


class TakeMessageArgs(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    callback_number: str | None = Field(default=None, description="Where the team should call back, if not caller id")


def confirmation_text(business: str, service: str, label: str) -> str:
    who = business or "us"
    return f"{who}: your {service or 'booking'} is confirmed for {label}. Call us if you need to change it."


@tool("send_confirmation", SendConfirmationArgs, "Send the caller a confirmation of their booking.",
      checked_by="only the caller's own booking; one message per booking and channel; adapter off = logged, not sent")
async def send_confirmation(env: ToolEnv, args: SendConfirmationArgs) -> dict[str, Any]:
    contact = await env.contact()
    booking: Booking = await target_booking(env, args.booking_id)
    channel = args.channel or env.ctx.spec.after_call.confirmation_channel
    to = contact.phone_e164 if channel == "sms" else contact.email
    if not to:
        raise AppError("no_email", "The caller has no email address on file.", status=409)
    env.key("send_confirmation", booking.id, channel)
    earlier = await env.session.scalar(select(Message).where(
        Message.booking_id == booking.id, Message.channel == channel, Message.status != "failed"))
    if earlier is not None:
        return {"sent": earlier.status == "sent", "status": earlier.status, "channel": channel, "to": to,
                "already_sent": True}
    service = await env.session.get(Service, booking.service_id)
    body = confirmation_text(env.ctx.spec.business_name, service.name if service else "",
                             spoken_label(booking.starts_at, await env.tz()))
    msg = await send_message(env.session, env.ctx.org_id, env.messenger, channel, to, body,
                             subject="Your booking is confirmed", call_id=env.ctx.call_id, booking_id=booking.id,
                             contact_id=contact.id)
    if msg.status == "failed":
        raise AppError("send_failed", f"The {channel} could not be sent.", status=502)
    return {"sent": msg.status == "sent", "status": msg.status, "channel": channel, "to": to}


@tool("send_webhook", SendWebhookArgs, "Notify the business's own system of an event.",
      checked_by="event name from a fixed list; signed with HMAC-SHA256; retried 3 times")
async def send_webhook(env: ToolEnv, args: SendWebhookArgs) -> dict[str, Any]:
    data = {**args.data, "call_id": str(env.ctx.call_id) if env.ctx.call_id else None}
    await emit(env, args.event, data)
    return {"queued": True, "event": args.event}


@tool("take_message", TakeMessageArgs, "Write down a message for the team when nobody can take the call.",
      checked_by="callback number normalised to E.164; saved on the contact and sent as a webhook")
async def take_message(env: ToolEnv, args: TakeMessageArgs) -> dict[str, Any]:
    number = env.phone(args.callback_number) if args.callback_number else env.ctx.caller_number
    if env.ctx.contact_id:
        contact = await env.contact()
        stamp = env.now.astimezone(await env.tz()).strftime("%Y-%m-%d %H:%M")
        contact.notes = (contact.notes + "\n" if contact.notes else "") + f"{stamp} message: {args.message}"
    env.remember("message_taken", True)
    await emit(env, "message.taken", {"message": args.message, "callback_number": number,
                                        "contact_id": str(env.ctx.contact_id) if env.ctx.contact_id else None,
                                        "call_id": str(env.ctx.call_id) if env.ctx.call_id else None})
    return {"taken": True, "callback_number": number}
