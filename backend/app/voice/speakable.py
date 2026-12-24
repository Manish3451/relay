"""Text → what the voice should actually read. Runs on every sentence just before it is spoken.

    "**Done** 🎉 — Thursday"     →  "Done , Thursday"
    "Booking RB1042"             →  "Booking R B 1 0 4 2"   (a code is read character by character)
    "+15550142277"               →  "5 5 5, 0 1 4, 2 2 7 7" (a phone number is read in groups, like a person does)

Adapted from Earshot (backend/app/voice/speakable.py); the phone rule is new for Relay.
"""

from __future__ import annotations

import re

MARKDOWN = re.compile(r"[*_#`~>|]+")
EMOJI = re.compile("[\U0001f000-\U0001faff☀-➿️‍]+")
DASH = re.compile(r"\s+[—–]\s+|[—–]")  # an em/en dash is a pause; "5-7" (a plain hyphen) stays a range
CODE = re.compile(r"\b([A-Z]{2,4})(\d{3,})\b")
US_PHONE = re.compile(r"\+?1?[\s-]?\(?(\d{3})\)?[\s-]?(\d{3})[\s-]?(\d{4})\b")
NARRATION = re.compile(r"\s*\(?\b(the )?call (has )?(now )?ended\b[.!]?\)?", re.I)


def _spell(m: re.Match[str]) -> str:
    return " ".join(m.group(1)) + " " + " ".join(m.group(2))


def _phone(m: re.Match[str]) -> str:
    return ", ".join(" ".join(g) for g in m.groups())


def speakable(text: str) -> str:
    text = NARRATION.sub("", text)
    text = MARKDOWN.sub("", text)
    text = EMOJI.sub("", text)
    text = DASH.sub(", ", text)
    text = US_PHONE.sub(_phone, text)
    text = CODE.sub(_spell, text)
    return re.sub(r"\s+", " ", text).strip(" ,")
