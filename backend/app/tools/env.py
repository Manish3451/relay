"""What a tool handler gets: the org's database session, the call's context, the calendar and the messenger.

Code, never the model, fills in who and what: the contact comes from ctx.contact_id (set by find/create contact),
the call from ctx.call_id, and idempotency keys from key(). A handler can only ask for ids it is allowed to touch.
"""

from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

import phonenumbers
from sqlalchemy.ext.asyncio import AsyncSession

from app.calendar.service import CalendarService
from app.core.errors import AppError
from app.core.phones import normalize_phone
from app.db.models import Contact
from app.messaging.port import MessagingPort
from app.tools.contract import ToolContext


@dataclass
class ToolEnv:
    session: AsyncSession
    ctx: ToolContext
    calendar: CalendarService
    messenger: MessagingPort
    now: datetime
    after_commit: list[Callable[[], Awaitable[None]]] = field(default_factory=list)  # run once the data is saved
    idempotency_key: str | None = None  # the key this run used, for the tool_runs row

    def key(self, tool: str, *parts: object) -> str:
        """sha256(call, tool, parts...): the same request on the same call always gives the same key."""
        raw = "|".join([str(self.ctx.call_id or "-"), tool, *(str(p) for p in parts)])
        self.idempotency_key = hashlib.sha256(raw.encode()).hexdigest()
        return self.idempotency_key

    def region(self) -> str:
        """Read a bare local number ("555 014 2277") in the caller's own country."""
        if self.ctx.caller_number:
            try:
                return phonenumbers.region_code_for_number(phonenumbers.parse(self.ctx.caller_number)) or "US"
            except phonenumbers.NumberParseException:
                pass
        return "US"

    def phone(self, raw: str) -> str:
        return normalize_phone(raw, self.region())  # InvalidPhone → error "invalid_phone" in the executor

    async def contact(self) -> Contact:
        if self.ctx.contact_id is None:
            raise AppError("no_contact", "Find or create the caller's contact first.", status=409)
        contact = await self.session.get(Contact, self.ctx.contact_id)
        if contact is None:
            raise AppError("no_contact", "The caller's contact no longer exists.", status=409)
        return contact

    async def tz(self) -> ZoneInfo:
        return await self.calendar.tz()

    def remember(self, key: str, value: object) -> None:
        self.ctx.memory[key] = value

    def later(self, fn: Callable[[], Awaitable[None]]) -> None:
        self.after_commit.append(fn)
