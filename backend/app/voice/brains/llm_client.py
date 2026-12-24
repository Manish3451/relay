"""A small client for any OpenAI-compatible chat API (OpenRouter by default), adapted from Earshot's core/llm.py.

Plain HTTP keeps every step visible: the request body, retries with backoff, and a hard spending cap.

    LLMClient.chat(messages, tools) ──POST {LLM_BASE_URL}/chat/completions──► LLMResult(content, tool_calls, cost)
                                     408/429/5xx or a network error → retried (0.5 s, 1 s, 2 s), then LLMError
    CostMeter: once LLM_MAX_COST_USD is spent in this process, every further call raises BudgetExceeded

Not streamed on purpose: the orchestrator checks every reply (times must come from tools) BEFORE it is spoken,
so it needs the whole reply first. The instant "Okay." acknowledgement covers the wait.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

log = logging.getLogger(__name__)
RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}


class LLMError(RuntimeError):
    """The model call failed after all retries, or the reply was unusable."""


class BudgetExceeded(LLMError):
    """Spending reached the cap; no further calls are made."""


@dataclass(frozen=True)
class LLMToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResult:
    content: str
    tool_calls: list[LLMToolCall]
    cost_usd: float
    latency_ms: float
    message: dict[str, Any] = field(default_factory=dict)  # the assistant message, to send back next turn


@dataclass
class CostMeter:
    limit_usd: float
    spent_usd: float = 0.0
    calls: int = 0

    def check(self) -> None:
        if self.spent_usd >= self.limit_usd:
            raise BudgetExceeded(f"spent ${self.spent_usd:.4f} of the ${self.limit_usd:.2f} cap")

    def add(self, cost: float) -> None:
        self.calls += 1
        self.spent_usd += cost


class LLMClient:
    def __init__(self, base_url: str, api_key: str, model: str, meter: CostMeter, retries: int = 2,
                 timeout_s: float = 20.0, transport: httpx.AsyncBaseTransport | None = None):
        self.model, self.meter, self.retries = model, meter, retries
        self.http = httpx.AsyncClient(base_url=base_url, timeout=timeout_s, transport=transport,
                                      headers={"Authorization": f"Bearer {api_key}", "X-Title": "Relay"},
                                      limits=httpx.Limits(keepalive_expiry=120))

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None,
                   temperature: float = 0.2, max_tokens: int = 400, model: str | None = None) -> LLMResult:
        self.meter.check()
        payload: dict[str, Any] = {"model": model or self.model, "messages": messages, "temperature": temperature,
                                   "max_tokens": max_tokens, "usage": {"include": True}}
        if tools:
            payload["tools"] = tools
        data, latency_ms = await self._post(payload)
        try:
            msg = data["choices"][0]["message"]
        except (KeyError, IndexError) as exc:
            raise LLMError(f"unexpected response: {str(data)[:200]}") from exc
        calls = []
        for tc in msg.get("tool_calls") or []:
            try:
                args = json.loads(tc["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            calls.append(LLMToolCall(tc["id"], tc["function"]["name"], args if isinstance(args, dict) else {}))
        cost = float((data.get("usage") or {}).get("cost") or 0.0)
        self.meter.add(cost)
        message = {k: v for k, v in msg.items() if k in ("role", "content", "tool_calls")}
        message.setdefault("role", "assistant")
        return LLMResult(msg.get("content") or "", calls, cost, latency_ms, message)

    async def _post(self, payload: dict[str, Any]) -> tuple[dict[str, Any], float]:
        last = "unknown error"
        for attempt in range(self.retries + 1):
            start = time.perf_counter()
            try:
                r = await self.http.post("/chat/completions", json=payload)
                latency = (time.perf_counter() - start) * 1000
                if r.status_code in RETRYABLE_STATUS:
                    last = f"HTTP {r.status_code}"
                elif r.status_code >= 400:
                    raise LLMError(f"HTTP {r.status_code}: {r.text[:200]}")
                else:
                    data = r.json()
                    if "error" not in data:
                        return data, latency
                    last = str(data["error"])[:200]
            except httpx.TransportError as exc:
                last = f"{type(exc).__name__}"
            if attempt < self.retries:
                await asyncio.sleep(0.5 * 2**attempt)
        raise LLMError(f"failed after {self.retries + 1} attempts: {last}")

    async def aclose(self) -> None:
        await self.http.aclose()
