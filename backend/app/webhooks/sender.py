"""Webhooks out: an event becomes one delivery row per subscribed endpoint, then is POSTed, signed, with retries.

    send_event(session, org_id, "booking.created", data)   inside the caller's transaction: rows only, no network
          │   (so a booking that rolls back never announces itself)
          ▼
    deliver_pending(now)   scheduler tick (and kick() right after a commit, for speed)
          claims due rows FOR UPDATE SKIP LOCKED ─► POST, X-Relay-Signature
              2xx             delivered
              4xx (not 429)   failed: retrying will not help
              5xx/429/timeout retry in 1 min, then 5 min; failed after MAX_ATTEMPTS tries
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Webhook, WebhookDelivery
from app.db.session import system_session
from app.webhooks.signing import sign

log = logging.getLogger(__name__)

EVENTS = ("call.started", "call.ended", "call.extracted", "booking.created", "booking.cancelled", "booking.rescheduled",
          "callback.scheduled", "transfer.requested", "message.taken", "ping")
MAX_ATTEMPTS = 3
RETRY_AFTER = (timedelta(minutes=1), timedelta(minutes=5))
TIMEOUT_S = 5.0
_tasks: set[asyncio.Task[Any]] = set()


def envelope(delivery: WebhookDelivery) -> dict[str, Any]:
    return {"id": str(delivery.id), "event": delivery.event, "created_at": delivery.created_at.isoformat(),
            "org_id": str(delivery.org_id), "data": delivery.payload}


async def send_event(session: AsyncSession, org_id: uuid.UUID, event: str, data: dict[str, Any],
                     now: datetime | None = None) -> int:
    """Queue `event` for every active endpoint that subscribed to it ("*" = all). Returns how many were queued."""
    if event not in EVENTS:
        raise ValueError(f"unknown webhook event {event!r}")
    hooks = await session.scalars(select(Webhook).where(Webhook.org_id == org_id, Webhook.active.is_(True)))
    count = 0
    for hook in hooks:
        if event in hook.events or "*" in hook.events or event == "ping":
            session.add(WebhookDelivery(org_id=org_id, webhook_id=hook.id, event=event,
                                        payload=json.loads(json.dumps(data, default=str)),
                                        next_attempt_at=now or datetime.now(UTC),
                                        created_at=now or datetime.now(UTC)))
            count += 1
    await session.flush()
    return count


async def _post(client: httpx.AsyncClient, hook: Webhook, delivery: WebhookDelivery, now: datetime) -> int | None:
    body = json.dumps(envelope(delivery), separators=(",", ":")).encode()
    signature = sign(hook.signing_secret, body, int(now.timestamp()))
    headers = {"Content-Type": "application/json", "User-Agent": "Relay-Webhooks/1",
               "X-Relay-Event": delivery.event, "X-Relay-Signature": signature}
    try:
        r = await client.post(hook.url, content=body, headers=headers)
        return r.status_code
    except httpx.HTTPError as exc:
        log.info("webhook %s to %s: %s", delivery.event, hook.url, type(exc).__name__)
        return None


async def deliver_pending(now: datetime | None = None, limit: int = 50,
                          transport: httpx.AsyncBaseTransport | None = None) -> int:
    """Try every due delivery once. Returns how many were delivered now."""
    now = now or datetime.now(UTC)
    delivered = 0
    async with system_session() as s, httpx.AsyncClient(timeout=TIMEOUT_S, transport=transport) as client:
        rows = (await s.execute(
            select(WebhookDelivery, Webhook).join(Webhook, Webhook.id == WebhookDelivery.webhook_id)
            .where(WebhookDelivery.status == "pending", WebhookDelivery.next_attempt_at <= now)
            .order_by(WebhookDelivery.next_attempt_at).limit(limit)
            .with_for_update(skip_locked=True, of=WebhookDelivery))).all()
        for delivery, hook in rows:
            code = await _post(client, hook, delivery, now)
            delivery.attempts += 1
            delivery.last_status_code = code
            if code is not None and code < 300:
                delivery.status, delivery.next_attempt_at = "delivered", None
                delivered += 1
            elif (code is not None and 400 <= code < 500 and code != 429) or delivery.attempts >= MAX_ATTEMPTS:
                delivery.status, delivery.next_attempt_at = "failed", None
            else:
                delivery.next_attempt_at = now + RETRY_AFTER[min(delivery.attempts, len(RETRY_AFTER)) - 1]
    return delivered


def kick() -> None:
    """Deliver now in the background (after a commit), instead of waiting for the next scheduler tick."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    task = loop.create_task(_safe_deliver())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def _safe_deliver() -> None:
    try:
        await deliver_pending()
    except Exception:  # the tick will try again; a webhook must never break a call
        log.exception("background webhook delivery failed")
