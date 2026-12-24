"""The LLM brain against a mocked OpenRouter (httpx MockTransport): no network, no spend."""

from __future__ import annotations

import json
import uuid

import httpx
import pytest

from app.agents.templates import spec_for
from app.core.config import Settings
from app.tools.executor import ToolContext
from app.voice.brains import llm_client
from app.voice.brains.factory import build_brain
from app.voice.brains.llm_client import BudgetExceeded, CostMeter, LLMClient, LLMError
from app.voice.brains.openrouter import OpenRouterBrain
from app.voice.brains.rules import RuleBrain
from app.voice.orchestrator import Conversation
from app.voice.recorder import MemoryRecorder
from app.voice.speech.factory import ProviderNotConfigured

from .fakes import FakeTools, week_slots
from .test_orchestrator import NOW, TZ


def _reply(content: str = "", tool_calls: list | None = None, cost: float = 0.0001) -> httpx.Response:
    msg: dict = {"role": "assistant", "content": content}
    if tool_calls:
        msg["tool_calls"] = [{"id": f"c{i}", "type": "function",
                              "function": {"name": name, "arguments": json.dumps(args)}}
                             for i, (name, args) in enumerate(tool_calls)]
    return httpx.Response(200, json={"choices": [{"message": msg}], "usage": {"cost": cost}})


def _client(responses: list[httpx.Response], seen: list[dict], limit: float = 1.0) -> LLMClient:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return responses.pop(0)
    return LLMClient("https://llm.test/api/v1", "sk-test", "openai/gpt-4o-mini", CostMeter(limit),
                     transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
def _no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    async def instant(_s: float) -> None:
        return None
    monkeypatch.setattr(llm_client.asyncio, "sleep", instant)


async def test_llm_brain_calls_a_tool_then_answers_from_its_result() -> None:
    seen: list[dict] = []
    brain = OpenRouterBrain(_client([
        _reply("Hello, how can I help?"),
        _reply(tool_calls=[("check_availability", {"service": "Repair", "day": "2026-12-22"})]),
        _reply("Tuesday has openings in the morning and the afternoon. Which suits you?"),
        _reply(tool_calls=[("end_call", {"outcome": "info_given"})]),
    ], seen))
    spec = spec_for("booking", "Northfield Home Services")
    tools = FakeTools(week_slots(NOW.replace(hour=0)))
    conv = Conversation(spec=spec, tools=tools, brain=brain, ctx=ToolContext(org_id=uuid.uuid4(), call_id=None,
                        spec=spec, state="greet"), tz=TZ, services=["Repair"], recorder=MemoryRecorder(),
                        clock=lambda: NOW)
    opening = await conv.start()
    assert opening.text.endswith("Hello, how can I help?")
    reply = await conv.user("Can I get a repair on Tuesday?")
    assert reply.text.startswith("Tuesday has openings")
    assert [r.name for r in reply.tool_results] == ["check_availability"]
    assert seen[1]["tools"] and seen[2]["messages"][-1]["role"] == "tool"  # the tool result went back
    assert seen[1]["messages"][-1] == {"role": "user", "content": "Can I get a repair on Tuesday?"}
    done = await conv.user("That's all, thanks.")
    assert done.ended and done.outcome == "info_given"


async def test_retries_then_gives_up() -> None:
    seen: list[dict] = []
    client = _client([httpx.Response(503), httpx.Response(429), _reply("ok")], seen)
    assert (await client.chat([{"role": "user", "content": "hi"}])).content == "ok"
    client = _client([httpx.Response(500)] * 3, seen)
    with pytest.raises(LLMError, match="3 attempts"):
        await client.chat([{"role": "user", "content": "hi"}])
    client = _client([httpx.Response(401, text="bad key")], seen)
    with pytest.raises(LLMError, match="401"):
        await client.chat([{"role": "user", "content": "hi"}])


async def test_spending_cap_stops_further_calls() -> None:
    seen: list[dict] = []
    client = _client([_reply("one", cost=0.02), _reply("two")], seen, limit=0.01)
    await client.chat([{"role": "user", "content": "hi"}])
    with pytest.raises(BudgetExceeded):
        await client.chat([{"role": "user", "content": "hi"}])
    assert len(seen) == 1


def test_brain_factory() -> None:
    spec = spec_for("booking", "Northfield Home Services")
    assert isinstance(build_brain(Settings(), spec), RuleBrain)
    with pytest.raises(ProviderNotConfigured):
        build_brain(Settings(llm_provider="openrouter"), spec)
