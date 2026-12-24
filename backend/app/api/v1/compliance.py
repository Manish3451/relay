"""Ask the compliance guard: may this contact be called at this time? (The scheduler asks the same function.)"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter

from app.api.deps import Ctx, Db
from app.core.errors import not_found
from app.db.models import Contact
from app.scheduler.compliance import check_outbound
from app.scheduler.schemas import ComplianceOut

router = APIRouter(prefix="/v1/compliance", tags=["outbound"])


@router.get("/check", response_model=ComplianceOut)
async def check(contact_id: uuid.UUID, ctx: Ctx, db: Db, at: datetime | None = None) -> ComplianceOut:
    contact = await db.get(Contact, contact_id)
    if contact is None:
        raise not_found("contact")
    verdict = await check_outbound(db, ctx.org_id, contact, at or datetime.now(UTC))
    return ComplianceOut(allowed=verdict.allowed, reasons=verdict.reasons, next_allowed_at=verdict.next_allowed_at)
