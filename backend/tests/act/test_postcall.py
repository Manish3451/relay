"""Post-call: outcome from the tool log, confirmation, CRM note, webhook, follow-up; once per call."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.db.models import Call, Contact, Message, ScheduledCall, ToolRun, Webhook, WebhookDelivery
from app.db.session import org_session
from app.postcall.service import derive_outcome, run_post_call
from app.tools.contract import ToolCall
from app.tools.executor import DbToolExecutor
from tests.act.conftest import NOW, World


def test_derive_outcome() -> None:
    assert derive_outcome("booked", ["check_availability"]) == ("no_action", True)
    assert derive_outcome("booked", ["book_slot"]) == ("booked", False)
    assert derive_outcome(None, ["transfer_to_human"]) == ("transferred", False)
    assert derive_outcome("wrong_number", []) == ("wrong_number", False)


async def _end(w: World, outcome: str | None) -> None:
    async with org_session(w.org_id) as s:
        call = await s.get(Call, w.call_id)
        call.outcome, call.ended_at, call.duration_ms, call.status = outcome, NOW, 64_000, "ended"


async def test_booked_call_gets_confirmation_note_webhook(world: World) -> None:
    async with org_session(world.org_id) as s:
        s.add(Webhook(org_id=world.org_id, url="https://biz.example/h", events=["call.ended"], signing_secret="s"))
    world.spec.after_call.send_confirmation = True
    run = DbToolExecutor()
    avail = await run.run(world.ctx("collect"), ToolCall("check_availability", {"day": "2027-01-05"}))
    await run.run(world.ctx("act"), ToolCall("book_slot", {"slot_id": avail.data["slots"][0]["slot_id"]}))
    await _end(world, "booked")
    report = await run_post_call(world.org_id, world.call_id, now=NOW)
    assert report.outcome == "booked" and report.steps == ["summary", "confirmation", "crm", "webhook"]
    assert "Booked Boiler repair for Tue 05 Jan, 9 AM" in report.summary
    again = await run_post_call(world.org_id, world.call_id, now=NOW)
    assert again.skipped
    async with org_session(world.org_id) as s:
        assert len(list(await s.scalars(select(Message)))) == 1
        assert "booked" in (await s.get(Contact, world.contact_id)).notes
        assert (await s.scalar(select(WebhookDelivery))).event == "call.ended"
        tools = sorted(r.tool for r in await s.scalars(select(ToolRun).where(ToolRun.tool.like("postcall.%"))))
    assert tools == ["postcall.confirmation", "postcall.crm", "postcall.summary", "postcall.webhook"]


async def test_false_claim_is_corrected_and_follow_up_created_once(world: World) -> None:
    await _end(world, "booked")
    report = await run_post_call(world.org_id, world.call_id, now=NOW)
    assert report.outcome == "no_action" and "does not support" in report.summary and "follow_up" in report.steps
    async with org_session(world.org_id) as s:
        follow = list(await s.scalars(select(ScheduledCall).where(ScheduledCall.source == "follow_up")))
    assert len(follow) == 1 and follow[0].due_at == NOW + timedelta(hours=24)
