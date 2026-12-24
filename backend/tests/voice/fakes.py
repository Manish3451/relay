"""A fake tool layer with the same inputs and outputs as app/tools (DbToolExecutor), kept in memory.

It enforces the same two rules the real one does (tool allowed in the state; one booking per slot), so orchestrator
tests exercise the real decisions without a database. DB-backed behaviour is tested in tests/act.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from app.core.phones import InvalidPhone, normalize_phone
from app.tools.contract import ToolCall, ToolContext, ToolResult


def _err(code: str, message: str = "") -> ToolResult:
    return ToolResult(ok=False, error=code, data={"error": code, "message": message or code})


@dataclass
class FakeTools:
    slots: list[datetime]  # free start times (aware)
    service: str = "Repair"
    contacts: dict[str, dict[str, Any]] = field(default_factory=dict)  # phone → contact view
    bookings: list[dict[str, Any]] = field(default_factory=list)
    knowledge: dict[str, str] = field(default_factory=dict)  # keyword → passage
    down: set[str] = field(default_factory=set)  # tools that answer "unavailable"
    transfer_ok: bool = True
    calls: list[ToolCall] = field(default_factory=list)

    def schemas(self, names: set[str]) -> list[dict[str, Any]]:
        return [{"type": "function", "function": {"name": n, "parameters": {"type": "object"}}} for n in sorted(names)]

    async def run(self, ctx: ToolContext, call: ToolCall) -> ToolResult:
        self.calls.append(call)
        if call.name not in ctx.spec.flow.tools_for(ctx.state):
            return _err("not_allowed")
        if call.name in self.down:
            return _err("unavailable")
        handler = getattr(self, "_" + call.name)
        return await handler(ctx, call.args)

    def _slot(self, start: datetime) -> dict[str, Any]:
        return {"slot_id": f"s-{int(start.timestamp())}", "label": start.isoformat(), "starts_at": start.isoformat(),
                "with": "Tech 1"}

    def _taken(self) -> set[str]:
        return {b["starts_at"] for b in self.bookings if b["status"] == "confirmed"}

    async def _check_availability(self, ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
        day = args.get("day")
        part = args.get("part_of_day")
        free = [s for s in self.slots if s.isoformat() not in self._taken()]

        def fits(s: datetime) -> bool:
            if day and s.date().isoformat() != day:
                return False
            if part == "morning":
                return s.hour < 12
            if part == "afternoon":
                return 12 <= s.hour < 17
            if part == "evening":
                return s.hour >= 17
            return True

        offered = [self._slot(s) for s in free if fits(s)][:6]
        later = [self._slot(s) for s in free if day and s.date().isoformat() > day]
        return ToolResult(ok=True, data={"service": self.service, "day": day, "part_of_day": part, "slots": offered,
                                         "next_available": later[0] if not offered and later else None})

    async def _find_contact(self, ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
        try:
            phone = normalize_phone(args.get("phone") or ctx.caller_number or "")
        except InvalidPhone:
            return _err("invalid_phone")
        c = self.contacts.get(phone)
        if not c:
            return ToolResult(ok=True, data={"found": False, "phone": phone})
        ctx.contact_id = uuid.UUID(c["contact_id"])
        return ToolResult(ok=True, data={"found": True, **c})

    async def _create_contact(self, ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
        try:
            phone = normalize_phone(args.get("phone") or "")
        except InvalidPhone:
            return _err("invalid_phone")
        c = self.contacts.setdefault(phone, {"contact_id": str(uuid.uuid4()), "name": args["name"], "phone": phone})
        ctx.contact_id = uuid.UUID(c["contact_id"])
        return ToolResult(ok=True, data={"created": True, **c})

    async def _update_contact(self, ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
        return ToolResult(ok=True, data={"updated": True, **args})

    def _booking(self, ctx: ToolContext, starts_at: str) -> dict[str, Any]:
        return {"booking_id": str(uuid.uuid4()), "service": self.service, "with": "Tech 1", "starts_at": starts_at,
                "label": starts_at, "status": "confirmed", "contact_id": str(ctx.contact_id)}

    async def _book_slot(self, ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
        if ctx.contact_id is None:
            return _err("no_contact")
        start = datetime.fromtimestamp(int(args["slot_id"][2:]), self.slots[0].tzinfo).isoformat()
        if start in self._taken():
            return _err("slot_taken", "That time was just booked.")
        b = self._booking(ctx, start)
        self.bookings.append(b)
        return ToolResult(ok=True, data={"booked": True, "already_booked": False, **b})

    async def _find_bookings(self, ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
        mine = [b for b in self.bookings if b["contact_id"] == str(ctx.contact_id) and b["status"] == "confirmed"]
        return ToolResult(ok=True, data={"bookings": mine})

    async def _reschedule_booking(self, ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
        old = next(b for b in self.bookings if b["booking_id"] == args["booking_id"])
        start = datetime.fromtimestamp(int(args["new_slot_id"][2:]), self.slots[0].tzinfo).isoformat()
        if start in self._taken():
            return _err("slot_taken")
        old["status"] = "cancelled"
        new = self._booking(ctx, start)
        self.bookings.append(new)
        return ToolResult(ok=True, data={"rescheduled": True, "previous_booking_id": old["booking_id"], **new})

    async def _cancel_booking(self, ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
        b = next(b for b in self.bookings if b["booking_id"] == args["booking_id"])
        b["status"] = "cancelled"
        return ToolResult(ok=True, data={"cancelled": True, **b})

    async def _send_confirmation(self, ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
        return ToolResult(ok=True, data={"sent": False, "status": "logged_not_sent", "channel": "sms"})

    async def _transfer_to_human(self, ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
        if not self.transfer_ok:
            return _err("outside_hours", "take a message")
        return ToolResult(ok=True, data={"transferred": True, "to": "+15550100000", "reason": args["reason"]})

    async def _take_message(self, ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
        return ToolResult(ok=True, data={"taken": True})

    async def _schedule_callback(self, ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
        if ctx.contact_id is None:
            return _err("no_contact")
        return ToolResult(ok=True, data={"scheduled": True, "scheduled_call_id": str(uuid.uuid4()),
                                         "due_at": args["when"], "label": args["when"]})

    async def _search_knowledge(self, ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
        q = args["query"].lower()
        hits = [{"chunk_id": k, "title": k, "text": v, "score": 1.0} for k, v in self.knowledge.items() if k in q]
        return ToolResult(ok=True, data={"query": args["query"], "hits": hits})

    async def _end_call(self, ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
        return ToolResult(ok=True, data={"ended": True, "outcome": args["outcome"]})


def week_slots(start: datetime, days: int = 7, hours: tuple[int, ...] = (9, 11, 14, 16)) -> list[datetime]:
    out = []
    for d in range(days):
        day = start + timedelta(days=d)
        for h in hours:
            out.append(day.replace(hour=h, minute=0, second=0, microsecond=0))
        out.append(day.replace(hour=16, minute=30, second=0, microsecond=0))
    return sorted(out)
