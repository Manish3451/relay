"""The "never invent a time" check: every clock time the agent is about to say must come from somewhere real.

    known times = times inside tool results this call (slots, bookings, callbacks) + times the caller said
    reply "I have 2 pm or 4:30 pm on Thursday"  → 2 pm and 4:30 pm must both be known, else that sentence is dropped

A language model can make up "3 pm" when the calendar said 2 pm and 4:30. This check runs on every reply before it
is spoken, whichever brain wrote it. (The rule brain only ever quotes tool results, so it always passes.)
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.voice import nlu

SAID_TIME = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)", re.I)
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")


def times_in_data(data: Any, tz: ZoneInfo) -> set[tuple[int, int]]:
    """Every (hour, minute) inside a tool result: ISO datetimes (in the business's zone) and spoken labels."""
    found: set[tuple[int, int]] = set()

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for v in value.values():
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)
        elif isinstance(value, str) and not ISO.match(value):
            found.update(said_times(value))  # a spoken label a tool wrote ("Thu 24 Dec, 5 PM") counts too
        elif isinstance(value, str):
            try:
                dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                return
            if dt.tzinfo is not None:
                dt = dt.astimezone(tz)
            found.add((dt.hour, dt.minute))

    walk(data)
    return found


def times_in_words(texts: Iterable[str]) -> set[tuple[int, int]]:
    out = set()
    for text in texts:
        t = nlu.parse_time(text)
        if t:
            out.add((t.hour, t.minute))
    return out


def said_times(text: str) -> list[tuple[int, int]]:
    out = []
    for m in SAID_TIME.finditer(text):
        hour, minute, ampm = int(m.group(1)), int(m.group(2) or 0), m.group(3).lower().replace(".", "")
        if hour > 12 or minute > 59:
            continue
        out.append((hour % 12 + (12 if ampm == "pm" else 0), minute))
    return out


def ground(text: str, known: set[tuple[int, int]]) -> tuple[str, list[tuple[int, int]]]:
    """The reply with every sentence that names an unknown time removed, and the unknown times found."""
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    kept, bad = [], []
    for sentence in sentences:
        unknown = [t for t in said_times(sentence) if t not in known]
        if unknown:
            bad.extend(unknown)
        else:
            kept.append(sentence)
    return " ".join(kept).strip(), bad
