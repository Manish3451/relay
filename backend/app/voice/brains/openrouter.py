"""The LLM brain: a language model (any OpenAI-compatible API, OpenRouter by default) proposes replies and tools.

PAID. Used only when LLM_PROVIDER=openrouter, LLM_API_KEY is set and the agent's brain is "openrouter".

    system prompt = the agent's prompt + the current state's instruction + facts (today, time zone, services)
    tools offered = every tool of the flow (and the "any state" tools); the brain moves into the state that
                    allows the one the model picks, and the orchestrator checks that move like any other
    end_call(outcome) from the model → Decision.end (the orchestrator checks the outcome)

The model sees tool results as tool messages, so it can only quote what tools returned; the orchestrator's
grounding check catches it when it does not.
"""

from __future__ import annotations

import json
from typing import Any

from app.tools.contract import ToolCall
from app.voice.brains.base import BrainView, Decision
from app.voice.brains.llm_client import LLMClient


class OpenRouterBrain:
    name = "openrouter"

    def __init__(self, client: LLMClient):
        self.client = client

    async def decide(self, view: BrainView) -> Decision:
        messages: list[dict[str, Any]] = view.scratch.setdefault("llm_messages", [])
        pending: list[str] = view.scratch.setdefault("llm_pending_ids", [])
        for call_id, ev in zip(pending, view.results, strict=False):
            messages.append({"role": "tool", "tool_call_id": call_id,
                             "content": json.dumps({"ok": ev.result.ok, **ev.result.data}, default=str)})
        pending.clear()
        if view.starting:
            # The platform has already spoken the disclosure ("Hi, this is Ava…"): the model continues from it
            # instead of saying hello a second time.
            said = f'The platform already said: "{view.spec.disclosure()}" Do not greet again.'
            messages.append({"role": "user", "content": f'[the call connected. {said} Now say, in your own words: '
                             f'"{view.spec.greeting}"]' if view.direction == "inbound" else
                             f"[the person picked up. {said} You called about: {view.purpose or 'a follow-up'}]"})
        elif view.user_text is not None:
            messages.append({"role": "user", "content": view.user_text})

        names = set(view.spec.flow.any_tools) | {t for s in view.spec.flow.states for t in s.tools}
        result = await self.client.chat([{"role": "system", "content": self._system(view)}, *messages],
                                        tools=view.tool_schemas(names), temperature=view.spec.brain.temperature,
                                        model=view.spec.brain.model)
        messages.append(result.message)
        if not result.tool_calls:
            return Decision(say=result.content.strip())

        calls, next_state, end = [], None, None
        for tc in result.tool_calls:
            if tc.name == "end_call":
                end = str(tc.arguments.get("outcome") or "no_action")
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": json.dumps({"ok": True})})
                continue
            state = view.state_for(tc.name)
            if state and state != view.state and next_state is None:
                next_state = state
            calls.append(ToolCall(tc.name, tc.arguments))
            pending.append(tc.id)
        if end and not calls:
            return Decision(say=result.content.strip() or "Thank you for calling. Goodbye.", end=end)
        return Decision(say="", tool_calls=calls, next_state=next_state)

    def interrupted(self, scratch: dict[str, Any], heard: str) -> None:
        messages: list[dict[str, Any]] = scratch.get("llm_messages", [])
        for msg in reversed(messages):
            if msg.get("role") == "assistant" and msg.get("content"):
                msg["content"] = heard + " [the caller interrupted here]"
                break

    @staticmethod
    def _system(view: BrainView) -> str:
        state = next((s for s in view.spec.flow.states if s.name == view.state), None)
        now = view.now.astimezone(view.tz)
        return "\n".join(filter(None, [
            view.spec.prompt,
            f"You are on a phone call ({view.direction}). Current step: {view.state}."
            + (f" Step instruction: {state.instruction}" if state and state.instruction else ""),
            f"Now: {now.strftime('%A %Y-%m-%d %H:%M')} ({view.tz.key}). Services: {', '.join(view.services) or 'one'}.",
            "Reply in one or two short spoken sentences, no lists or markdown. Only offer times that "
            "check_availability returned. Phone numbers must be complete before you use them.",
            f"Possible outcomes for end_call: {', '.join(view.spec.outcomes)}.",
        ]))
