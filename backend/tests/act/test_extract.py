"""The call → JSON: the request, the clean-up of the model's answer, and the after-call step (fake model)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date

import pytest
from sqlalchemy import select

from app.agents.templates import ORDER_FIELDS
from app.db.models import Agent, Call, ToolRun, Turn, Webhook, WebhookDelivery
from app.db.session import org_session
from app.postcall.extract import build_messages, coerce, parse_json, run_extraction
from app.schemas.agent_spec import Extraction
from tests.act.conftest import NOW, World


@dataclass
class _Result:
    content: str
    cost_usd: float = 0.0004


class FakeLLM:
    def __init__(self, reply: str | Exception):
        self.reply, self.seen = reply, []

    async def chat(self, messages, tools=None, temperature=0.2, max_tokens=400, model=None):
        self.seen.append(messages)
        if isinstance(self.reply, Exception):
            raise self.reply
        return _Result(self.reply)


ORDER = {"customer_name": "Dana Lee", "company": None, "phone": "+1 555 014 2277",
         "items": [{"product": "2.5 mm copper wire", "quantity": "200", "unit": "metres"},
                   {"product": "switch board", "quantity": 10, "unit": "pieces", "notes": "white"}],
         "delivery_date": "2027-01-08", "delivery_address": "12 Mill Lane", "notes": None}


def test_coerce_keeps_only_the_fields_each_in_its_type() -> None:
    raw = ORDER | {"invented_key": "x", "delivery_date": "next Friday", "items": ORDER["items"] + ["junk", {}]}
    out = coerce(ORDER_FIELDS, raw)
    assert list(out) == [f.name for f in ORDER_FIELDS]              # no extra keys, the agent's order
    assert out["phone"] == "+15550142277"
    assert out["delivery_date"] is None                              # not a date: null, never a guess
    assert out["items"] == [
        {"product": "2.5 mm copper wire", "quantity": 200, "unit": "metres", "notes": None},
        {"product": "switch board", "quantity": 10, "unit": "pieces", "notes": "white"},
    ]                                                                # "200" → 200; junk rows dropped
    assert coerce(ORDER_FIELDS, {})["items"] == []


def test_parse_json_tolerates_fences_and_chatter() -> None:
    assert parse_json('Here you go:\n```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('{"a": {"b": 2}} done') == {"a": {"b": 2}}
    with pytest.raises(ValueError):
        parse_json("sorry, no order")


def test_request_lists_the_keys_and_today() -> None:
    system = build_messages(ORDER_FIELDS, "Caller: hi", date(2027, 1, 4), "Asia/Kolkata")[0]["content"]
    assert "- items (list): a list of objects with keys product (text)" in system
    assert "Today is Monday 2027-01-04 (Asia/Kolkata)" in system
    assert "Never guess" in system


async def _order_call(w: World, *, fields: bool = True) -> None:
    async with org_session(w.org_id) as s:
        agent = await s.get(Agent, w.agent_id)
        spec = w.spec.model_copy(deep=True)
        spec.extraction = Extraction(enabled=fields, fields=ORDER_FIELDS)
        agent.draft = spec.model_dump(mode="json")
        for i, (who, text) in enumerate([("agent", "What would you like to order?"),
                                         ("caller", "200 metres of 2.5 mm copper wire, and 10 white switch boards"),
                                         ("caller", "Friday, to 12 Mill Lane. I'm Dana Lee.")]):
            s.add(Turn(org_id=w.org_id, call_id=w.call_id, idx=i, speaker=who, text=text, state="collect",
                       at_ms=i * 1000))
        s.add(Webhook(org_id=w.org_id, url="https://biz.example/h", events=["call.extracted"], signing_secret="s"))


async def test_after_the_call_the_order_is_saved_logged_and_sent(world: World) -> None:
    await _order_call(world)
    llm = FakeLLM(json.dumps(ORDER))
    data = await run_extraction(world.org_id, world.call_id, client=llm, now=NOW)
    assert data["items"][0]["quantity"] == 200 and data["customer_name"] == "Dana Lee"
    assert "Caller: 200 metres of 2.5 mm copper wire" in llm.seen[0][1]["content"]
    assert await run_extraction(world.org_id, world.call_id, client=llm, now=NOW) is None  # once per call
    assert len(llm.seen) == 1
    async with org_session(world.org_id) as s:
        assert (await s.get(Call, world.call_id)).extraction == data
        run = await s.scalar(select(ToolRun).where(ToolRun.tool == "postcall.extract"))
        assert run.ok and run.output["cost_usd"] == 0.0004
        assert (await s.scalar(select(WebhookDelivery))).event == "call.extracted"


async def test_a_failing_model_is_logged_and_nothing_is_saved(world: World) -> None:
    await _order_call(world)
    assert await run_extraction(world.org_id, world.call_id, client=FakeLLM(RuntimeError("down")), now=NOW) is None
    async with org_session(world.org_id) as s:
        assert (await s.get(Call, world.call_id)).extraction is None
        run = await s.scalar(select(ToolRun).where(ToolRun.tool == "postcall.extract"))
        assert not run.ok and "down" in run.error


async def test_no_fields_no_request(world: World) -> None:
    await _order_call(world, fields=False)
    llm = FakeLLM("{}")
    assert await run_extraction(world.org_id, world.call_id, client=llm, now=NOW) is None
    assert llm.seen == []
