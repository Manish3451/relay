"""The call → JSON. After the call, a language model reads the transcript and fills the agent's extraction fields.

    call ends ─► run_post_call (summary, confirmation, CRM, webhook …)       free, no model
              ─► run_extraction                                            PAID: one LLM request
                   transcript + the agent's fields ─► LLM ─► raw JSON
                   ─► coerce(): only the agent's keys, each forced to its type; what doesn't fit becomes null
                   ─► calls.extraction  +  webhook "call.extracted"  +  tool_runs "postcall.extract"

Example, the Order preset (app/agents/templates.py, ORDER_FIELDS):
    "200 metres of 2.5 mm copper wire and ten switch boards, Friday please"
    → {"items": [{"product": "2.5 mm copper wire", "quantity": 200, "unit": "metres", "notes": null},
                 {"product": "switch board", "quantity": 10, "unit": "pieces", "notes": null}],
       "delivery_date": "2027-01-08", ...}

The model is told to leave out what the caller never said; coerce() makes sure a wrong type can't slip through.
Runs once per call (a second run sees calls.extraction and stops). Skipped when the agent has no fields or no
LLM key is set.
"""

from __future__ import annotations

import json
import logging
import re
import time
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import select

from app.calendar.service import CalendarService
from app.core.config import get_settings
from app.db.models import Call, ToolRun, Turn
from app.db.session import org_session
from app.schemas.agent_spec import ExtractField, ItemField
from app.webhooks.sender import kick, send_event

log = logging.getLogger(__name__)

MAX_TRANSCRIPT = 30_000  # characters; a very long call keeps its end, where corrections and read-backs are


class Chat(Protocol):
    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None,
                   temperature: float = 0.2, max_tokens: int = 400, model: str | None = None) -> Any: ...


# ---------------------------------------------------------------- the request
def _describe(f: ExtractField) -> str:
    line = f"- {f.name} ({f.type})"
    if f.type == "list":
        cols = ", ".join(f"{i.name} ({i.type}){': ' + i.description if i.description else ''}" for i in f.item_fields)
        line += f": a list of objects with keys {cols}"
    if f.description:
        line += f" — {f.description}"
    return line


def _calendar(today: date, days: int = 14) -> str:
    """The next two weeks as a lookup table. Models are bad at weekday arithmetic (the eval caught "Friday" →
    a Wednesday), and good at reading a table: "Fri 2027-01-08"."""
    rows = []
    for n in range(days):
        d = today + timedelta(days=n)
        tag = " (today)" if n == 0 else " (tomorrow)" if n == 1 else ""
        rows.append(f"{d.strftime('%a')} {d.isoformat()}{tag}")
    return ", ".join(rows)


def build_messages(fields: list[ExtractField], transcript: str, today: date, tz: str) -> list[dict[str, str]]:
    keys = "\n".join(_describe(f) for f in fields)
    system = (
        "You read the transcript of a phone call and pull out data as JSON.\n"
        f"Return ONLY one JSON object with exactly these keys:\n{keys}\n\n"
        "Rules:\n"
        "- Use null (or [] for a list) when the caller never said it. Never guess or invent.\n"
        "- When the caller corrected or changed something, use the final version.\n"
        "- Only what the caller said or confirmed. No comments about the call itself.\n"
        f"- Today is {today.strftime('%A')} {today.isoformat()} ({tz}). Write dates as YYYY-MM-DD. Look the day up "
        f"in this calendar, don't count: {_calendar(today)}. \"Friday\" = the first Friday after today; "
        "\"next Monday\" = the first Monday after today. A date field stays null unless the caller named a day.\n"
        "- number: a JSON number (\"two hundred\" → 200). yes_no: true or false. phone: digits, with + and "
        "country code if said.\n"
        "- No text outside the JSON."
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": f"Transcript:\n{transcript}"}]


def transcript_of(turns: list[Turn]) -> str:
    lines = []
    for t in turns:
        said = t.heard_text if t.speaker == "agent" and t.heard_text else t.text  # what the caller really heard
        if said:
            lines.append(f"{'Caller' if t.speaker == 'caller' else 'Agent'}: {said}")
    text = "\n".join(lines)
    return text[-MAX_TRANSCRIPT:]


# ---------------------------------------------------------------- the answer
def parse_json(content: str) -> dict[str, Any]:
    """The model's reply → a dict. Tolerates ```json fences and a sentence around the object."""
    text = content.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fenced:
        text = fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end < start:
        raise ValueError("no JSON object in the reply")
    data = json.loads(text[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("the reply is not a JSON object")
    return data


def _number(v: Any) -> int | float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, int | float):
        n = float(v)
    elif isinstance(v, str) and (m := re.search(r"-?\d+(?:[.,]\d+)?", v.replace(",", ""))):
        n = float(m.group(0))
    else:
        return None
    return int(n) if n.is_integer() else n


def _value(kind: str, v: Any) -> Any:
    if v is None:
        return None
    if kind == "text":
        s = str(v).strip() if not isinstance(v, dict | list) else ""
        return s or None
    if kind == "number":
        return _number(v)
    if kind == "date":
        try:
            return date.fromisoformat(str(v).strip()[:10]).isoformat()
        except ValueError:
            return None
    if kind == "phone":
        s = str(v).strip()
        digits = re.sub(r"\D", "", s)
        return ("+" if s.startswith("+") else "") + digits if len(digits) >= 5 else None
    if kind == "yes_no":
        if isinstance(v, bool):
            return v
        s = str(v).strip().lower()
        return True if s in ("yes", "true", "y") else False if s in ("no", "false", "n") else None
    return None


def _items(cols: list[ItemField], v: Any) -> list[dict[str, Any]]:
    if not isinstance(v, list):
        return []
    rows = []
    for item in v:
        if not isinstance(item, dict):
            continue
        row = {c.name: _value(c.type, item.get(c.name)) for c in cols}
        if any(x is not None for x in row.values()):
            rows.append(row)
    return rows


def coerce(fields: list[ExtractField], raw: dict[str, Any]) -> dict[str, Any]:
    """Only the agent's keys, in its order, each forced to its type. Anything that doesn't fit becomes null."""
    return {f.name: _items(f.item_fields, raw.get(f.name)) if f.type == "list" else _value(f.type, raw.get(f.name))
            for f in fields}


async def extract(fields: list[ExtractField], transcript: str, today: date, tz: str, client: Chat,
                  model: str | None = None) -> tuple[dict[str, Any], float]:
    """One LLM request → (coerced data, cost in USD)."""
    result = await client.chat(build_messages(fields, transcript, today, tz), temperature=0.0, max_tokens=1500,
                               model=model)
    return coerce(fields, parse_json(result.content)), float(getattr(result, "cost_usd", 0.0))


# ---------------------------------------------------------------- after a call
def _client() -> Chat | None:
    from app.voice.brains.factory import _meter
    from app.voice.brains.llm_client import LLMClient

    s = get_settings()
    if s.llm_api_key is None:
        return None
    return LLMClient(s.llm_base_url, s.llm_api_key.get_secret_value(), s.llm_model, _meter(s.llm_max_cost_usd))


async def run_extraction(org_id: uuid.UUID, call_id: uuid.UUID, *, client: Chat | None = None,
                         now: datetime | None = None) -> dict[str, Any] | None:
    from app.postcall.service import _spec

    async with org_session(org_id) as s:
        call = await s.get(Call, call_id)
        if call is None or call.extraction is not None:
            return None
        spec = await _spec(s, call)
        if spec is None or not spec.extraction.enabled or not spec.extraction.fields:
            return None
        turns = list(await s.scalars(select(Turn).where(Turn.call_id == call_id).order_by(Turn.idx)))
        cal = CalendarService(s, org_id)
        tz = await cal.tz()
    fields = spec.extraction.fields
    if not any(t.speaker == "caller" for t in turns):
        data, cost, ms, error = coerce(fields, {}), 0.0, 0, None  # nobody spoke: every field empty, no request
    else:
        own = client is None
        client = client or _client()
        if client is None:
            return await _save_failure(org_id, call_id, "no LLM key (LLM_API_KEY) is set")
        t = time.perf_counter()
        try:
            today = (now or datetime.now(UTC)).astimezone(tz).date()
            data, cost = await extract(fields, transcript_of(turns), today, str(tz), client)
            error = None
        except Exception as exc:  # noqa: BLE001 - a failed extraction is logged; the call itself is fine
            log.warning("extraction failed for call %s: %s", call_id, exc)
            return await _save_failure(org_id, call_id, f"{type(exc).__name__}: {str(exc)[:200]}")
        finally:
            if own and hasattr(client, "aclose"):
                await client.aclose()
        ms = int((time.perf_counter() - t) * 1000)

    async with org_session(org_id) as s:
        call = await s.get(Call, call_id, with_for_update=True)
        if call is None or call.extraction is not None:
            return None
        call.extraction = data
        s.add(ToolRun(org_id=org_id, call_id=call_id, tool="postcall.extract", state="close", input={},
                      output={"fields": len(fields), "cost_usd": round(cost, 6)}, ok=error is None, error=error,
                      ms=ms))
        if spec.after_call.webhook:
            await send_event(s, org_id, "call.extracted", {"call_id": str(call_id), "number": call.number,
                                                           "extraction": data}, now or datetime.now(UTC))
    kick()
    return data


async def _save_failure(org_id: uuid.UUID, call_id: uuid.UUID, error: str) -> None:
    async with org_session(org_id) as s:
        s.add(ToolRun(org_id=org_id, call_id=call_id, tool="postcall.extract", state="close", input={},
                      output={}, ok=False, error=error, ms=0))
    return None
