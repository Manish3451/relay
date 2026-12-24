"""Webhook endpoints of the business's own system. The signing secret is shown in full once, at creation."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Response
from pydantic import AnyHttpUrl, BaseModel, Field, field_validator
from sqlalchemy import select

from app.api.deps import Ctx, Db, require_role
from app.core.errors import AppError
from app.db.models import Webhook, WebhookDelivery
from app.repositories.base import get_in_org
from app.schemas.common import Out
from app.webhooks import sender
from app.webhooks.signing import new_secret

router = APIRouter(prefix="/v1/webhooks", tags=["webhooks"], dependencies=[require_role("admin")])


def _events(v: list[str]) -> list[str]:
    bad = [e for e in v if e != "*" and e not in sender.EVENTS]
    if bad:
        raise ValueError(f"unknown events: {', '.join(bad)}")
    return sorted(set(v))


class WebhookOut(BaseModel):
    id: uuid.UUID
    url: str
    events: list[str]
    active: bool
    created_at: datetime
    signing_secret_preview: str


class WebhookCreated(WebhookOut):
    signing_secret: str


class WebhookCreate(BaseModel):
    url: AnyHttpUrl
    events: list[str] = Field(min_length=1)

    @field_validator("events")
    @classmethod
    def _check(cls, v: list[str]) -> list[str]:
        return _events(v)


class WebhookPatch(BaseModel):
    url: AnyHttpUrl | None = None
    events: list[str] | None = None
    active: bool | None = None

    @field_validator("events")
    @classmethod
    def _check(cls, v: list[str] | None) -> list[str] | None:
        return _events(v) if v is not None else None


class DeliveryOut(Out):
    id: uuid.UUID
    event: str
    status: str
    attempts: int
    last_status_code: int | None
    created_at: datetime


def _out(h: Webhook) -> WebhookOut:
    return WebhookOut(id=h.id, url=h.url, events=list(h.events), active=h.active, created_at=h.created_at,
                      signing_secret_preview=h.signing_secret[:10] + "…")


@router.get("", response_model=list[WebhookOut])
async def list_webhooks(ctx: Ctx, db: Db) -> list[WebhookOut]:
    hooks = await db.scalars(select(Webhook).where(Webhook.org_id == ctx.org_id).order_by(Webhook.created_at))
    return [_out(h) for h in hooks]


@router.post("", response_model=WebhookCreated, status_code=201)
async def create(body: WebhookCreate, ctx: Ctx, db: Db) -> WebhookCreated:
    h = Webhook(org_id=ctx.org_id, url=str(body.url), events=body.events, signing_secret=new_secret(), active=True)
    db.add(h)
    await db.flush()
    await db.refresh(h)
    return WebhookCreated(**_out(h).model_dump(), signing_secret=h.signing_secret)


@router.patch("/{hook_id}", response_model=WebhookOut)
async def patch(hook_id: uuid.UUID, body: WebhookPatch, ctx: Ctx, db: Db) -> WebhookOut:
    h = await get_in_org(db, Webhook, ctx.org_id, hook_id, "Webhook")
    fields = body.model_dump(exclude_unset=True)
    if "url" in fields:
        if fields["url"] is None:
            raise AppError("invalid", "url cannot be empty", status=422)
        fields["url"] = str(fields["url"])
    for key, value in fields.items():
        if value is not None:
            setattr(h, key, value)
    await db.flush()
    return _out(h)


@router.delete("/{hook_id}", status_code=204)
async def delete(hook_id: uuid.UUID, ctx: Ctx, db: Db) -> Response:
    await db.delete(await get_in_org(db, Webhook, ctx.org_id, hook_id, "Webhook"))
    return Response(status_code=204)


@router.get("/{hook_id}/deliveries", response_model=list[DeliveryOut])
async def deliveries(hook_id: uuid.UUID, ctx: Ctx, db: Db) -> list[WebhookDelivery]:
    await get_in_org(db, Webhook, ctx.org_id, hook_id, "Webhook")
    rows = await db.scalars(select(WebhookDelivery).where(WebhookDelivery.webhook_id == hook_id)
                            .order_by(WebhookDelivery.created_at.desc()).limit(100))
    return list(rows.all())


@router.post("/{hook_id}/test", status_code=202)
async def send_test(hook_id: uuid.UUID, ctx: Ctx, db: Db, background: BackgroundTasks) -> dict[str, int]:
    """Queues a `ping` to this endpoint only, then delivers it right after the response (commit first)."""
    h = await get_in_org(db, Webhook, ctx.org_id, hook_id, "Webhook")
    db.add(WebhookDelivery(org_id=ctx.org_id, webhook_id=h.id, event="ping",
                           payload={"message": "Test event from Relay"}, next_attempt_at=datetime.now(UTC)))
    await db.flush()
    background.add_task(sender.kick)
    return {"queued": 1}
