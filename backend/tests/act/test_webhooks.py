"""Webhooks: signature scheme, one delivery row per subscriber, retries on 5xx, give up on 4xx."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import httpx
import respx
from sqlalchemy import select

from app.db.models import Webhook, WebhookDelivery
from app.db.session import org_session
from app.webhooks.sender import deliver_pending, send_event
from app.webhooks.signing import sign, verify
from tests.act.conftest import World

NOW = datetime(2027, 1, 4, 17, tzinfo=UTC)


def test_signature_round_trip_and_replay() -> None:
    header = sign("whsec_x", b'{"a":1}', 1_800_000_000)
    assert verify("whsec_x", b'{"a":1}', header, 1_800_000_010)
    assert not verify("whsec_x", b'{"a":2}', header, 1_800_000_010)  # body changed
    assert not verify("whsec_y", b'{"a":1}', header, 1_800_000_010)  # wrong secret
    assert not verify("whsec_x", b'{"a":1}', header, 1_800_009_999)  # too old
    assert not verify("whsec_x", b'{"a":1}', "garbage", 1_800_000_000)


async def _hooks(w: World) -> None:
    async with org_session(w.org_id) as s:
        s.add_all([
            Webhook(org_id=w.org_id, url="https://biz.example/hook", events=["booking.created"],
                    signing_secret="whsec_test"),
            Webhook(org_id=w.org_id, url="https://biz.example/all", events=["*"], signing_secret="whsec_all"),
            Webhook(org_id=w.org_id, url="https://biz.example/other", events=["call.ended"],
                    signing_secret="whsec_o"),
        ])


async def _deliveries(w: World) -> list[WebhookDelivery]:
    async with org_session(w.org_id) as s:
        return list(await s.scalars(select(WebhookDelivery).order_by(WebhookDelivery.created_at)))


@respx.mock
async def test_event_is_signed_and_retried(world: World) -> None:
    await _hooks(world)
    async with org_session(world.org_id) as s:
        assert await send_event(s, world.org_id, "booking.created", {"booking_id": "b1"}, NOW) == 2
    seen: list[httpx.Request] = []

    def ok(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200)

    respx.post("https://biz.example/hook").mock(side_effect=ok)
    respx.post("https://biz.example/all").mock(return_value=httpx.Response(503))
    assert await deliver_pending(NOW) == 1
    body = seen[0].content
    assert verify("whsec_test", body, seen[0].headers["x-relay-signature"], int(NOW.timestamp()))
    assert json.loads(body)["event"] == "booking.created" and json.loads(body)["data"] == {"booking_id": "b1"}

    retry = [d for d in await _deliveries(world) if d.status == "pending"][0]
    assert retry.attempts == 1 and retry.next_attempt_at == NOW + timedelta(minutes=1)
    assert await deliver_pending(NOW) == 0  # not due yet
    await deliver_pending(NOW + timedelta(minutes=1))
    await deliver_pending(NOW + timedelta(minutes=7))
    failed = [d for d in await _deliveries(world) if d.webhook_id == retry.webhook_id][0]
    assert failed.status == "failed" and failed.attempts == 3 and failed.last_status_code == 503


@respx.mock
async def test_client_error_is_not_retried(world: World) -> None:
    await _hooks(world)
    async with org_session(world.org_id) as s:
        await send_event(s, world.org_id, "call.ended", {}, NOW)
    respx.post("https://biz.example/all").mock(return_value=httpx.Response(404))
    respx.post("https://biz.example/other").mock(side_effect=httpx.ConnectError("refused"))
    await deliver_pending(NOW)
    by_url = {d.last_status_code: d for d in await _deliveries(world)}
    assert by_url[404].status == "failed" and by_url[None].status == "pending"
