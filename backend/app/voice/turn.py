"""Smart turn (text version): how long to wait in this pause, judged from the caller's words so far.

    "I'd like to book for Thursday and"   ends on a joining word  → wait up to 1.2 s (more is surely coming)
    "my number is 555 014"                 ends on digits          → wait up to 1.2 s (people pause between groups)
    "can someone come out on"              ends mid-sentence       → wait up to 0.8 s
    "yes please." / "Thursday"             sounds finished         → the usual silence window (400 ms)

The words come from the early transcript (started at 200 ms of silence), so this costs no extra model call.
Adapted from Earshot (backend/app/duplex/turn.py): English rules first, Hindi joiners kept.
"""

from __future__ import annotations

import re

ENGLISH_HOLD = ("and or but because so that the a an to of with if when like um uh umm hmm er is my at on for "
                "about around maybe actually").split()
HINDI_HOLD = "और या कि तो लेकिन मगर क्योंकि के की का उम्म हम्म".split()
HOLD = set(ENGLISH_HOLD + HINDI_HOLD)
FINAL = set("yes no yeah yep nope okay ok thanks thank sure right fine great bye goodbye please perfect "
            "हाँ नहीं जी ठीक धन्यवाद".split())
WORD = re.compile(r"[\wऀ-ॿ]+")
WAIT_MS = {"unfinished": 1200, "unsure": 800, "finished": 0}  # 0 = the usual silence window


def wait_for(text: str) -> str:
    """unfinished | unsure | finished: how sure we are that the caller has said all they want to."""
    text = text.strip()
    if not text:
        return "finished"
    if text.endswith(("...", "…", ",")):
        return "unfinished"
    words = WORD.findall(text.lower())
    if text[-1] in ".?!।" or not words:
        return "finished"
    last = words[-1]
    if last in HOLD:
        return "unfinished"
    if last.isdigit() and 3 <= len(last) <= 4 and _digit_count(text) < 10:
        return "unfinished"  # "555 014": a phone number given in groups, more digits coming
    if len(words) <= 2 or last in FINAL:
        return "finished"
    return "unsure"


def _digit_count(text: str) -> int:
    return sum(ch.isdigit() for ch in text)
