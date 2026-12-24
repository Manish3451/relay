"""The pretend caller for SIMULATED calls: free, scripted, and reactive enough to survive any question order.

A fixed list of lines breaks as soon as the agent asks things in a different order. So the caller holds FACTS
(name, phone answers, service, time answers, confirm answers) and picks the one that answers what the agent just
asked:

    agent: "...and what's the best number to reach you?"   → next phone answer   ("It's 555 014...", then "2277.")
    agent: "I have 2 pm or 4:30 on Thursday. Which suits?" → next time answer    ("Thursday at 4:30 pm")
    agent: "Shall I book Thursday at 4:30 pm?"              → next confirm answer ("Actually, Friday..." → "Yes")
    agent: "Anything else?"                                 → closing line, then hang up

Each kind of answer is used in order and the last one repeats, so "change of mind once" and "phone in two
pieces" are just two answers in a row. It reads only the agent's words, never the agent's internals.
"""

from __future__ import annotations

import re

from eval.scenarios import DAY_NAMES, Persona
from eval.scoring import spoken_times


def _days(text: str) -> list[str]:
    """Day words in a caller's line ("tomorrow", "friday"): an offer must name the same day to be accepted."""
    low = text.lower()
    return [d for d in ["tomorrow", *(n.lower() for n in DAY_NAMES)] if d in low] or [""]

_ASK_ELSE = re.compile(r"\banything else\b|\bsomething else\b|\bhelp (you )?with anything\b", re.I)
_ASK_MESSAGE = re.compile(r"\b(message|pass (it|that) on|let (them|the team) know)\b", re.I)
_ASK_PHONE = re.compile(r"\b(phone|number|reach you|call you back on|digits)\b", re.I)
_ASK_NAME = re.compile(r"\b(your name|who am i speaking|who('s| is) calling|name please|full name|"
                       r"name for the booking|may i have your name|can i (get|have) your name)\b", re.I)
_CONFIRM = re.compile(r"\b(shall i|should i|do you want me to|want me to|confirm|is that (right|correct|ok)|"
                      r"that right|correct\?|go ahead|book (that|it|you)|lock (that|it) in)\b", re.I)
_ASK_TIME = re.compile(r"\b(what day|which day|what time|which time|when would|when works|when suits|"
                       r"which (one|suits|works)|would you like|i have|available|free|open|slots?|options?|"
                       r"morning or afternoon|prefer|does that work|sound good|work for you)\b", re.I)
_ASK_SERVICE = re.compile(r"\b(which service|what service|what (do|would) you (need|like)|what kind|"
                          r"what can i book|what is it for|what('s| is) the (appointment|booking) for)\b", re.I)
_ASK_CALLBACK = re.compile(r"\b(when|what time)\b.*\bcall (you )?back\b|\bcall (you )?back\b.*\b(when|what time)\b",
                           re.I)
_OPEN = re.compile(r"\b(how can i help|what can i (do|help)|how may i help|help you today)\b", re.I)


class ScriptedCaller:
    """Answers from a Persona's facts. reply() returns None to hang up."""

    simulated = True

    def __init__(self, persona: Persona):
        self.p = persona
        self.forced = list(persona.forced)
        self.opened = False
        self.closed = False
        self.used: dict[str, int] = {}
        self.said: list[str] = []

    def _next(self, kind: str, answers: tuple[str, ...]) -> str:
        i = self.used.get(kind, 0)
        self.used[kind] = i + 1
        return answers[min(i, len(answers) - 1)]

    def _say(self, line: str | None) -> str | None:
        if line:
            self.said.append(line)
        return line or None

    def _time_answer(self, agent_said: str) -> str:
        """Accept an offer that is exactly the time this caller wants; otherwise say the next time they want."""
        offered = spoken_times(agent_said)
        i = min(self.used.get("time", 0), len(self.p.time_answers) - 1)
        wanted = spoken_times(self.p.time_answers[i]) or spoken_times(self.p.time_answers[-1])
        day_ok = any(d in agent_said.lower() for d in _days(self.p.time_answers[i]))
        if len(offered) <= 2 and wanted and wanted <= offered and day_ok:
            self.used["time"] = i + 1
            return "Yes, that works."
        return self._next("time", self.p.time_answers)

    def first_line(self) -> str | None:
        """What the caller says right after the agent's greeting."""
        if self.forced:
            return self._say(self.forced.pop(0))
        self.opened = True
        return self._say(self.p.opening)

    def reply(self, agent_said: str) -> str | None:
        if self.closed:
            return None
        if self.forced:
            return self._say(self.forced.pop(0))
        if not self.opened:
            self.opened = True
            return self._say(self.p.opening)
        text = agent_said
        if _ASK_ELSE.search(text):
            self.closed = True
            return self._say(self.p.closing)
        if _ASK_CALLBACK.search(text) and self.p.callback_answers:
            return self._say(self._next("callback", self.p.callback_answers))
        if _ASK_MESSAGE.search(text) and not _ASK_PHONE.search(text):
            return self._say(self._next("message", (self.p.message,)))
        if _ASK_PHONE.search(text) and "?" in text:
            phone = self._next("phone", self.p.phone_answers)
            if _ASK_NAME.search(text) or re.search(r"\bname\b", text, re.I):  # "your name and the best number?"
                return self._say(f"I'm {self.p.name}. {phone}")
            return self._say(phone)
        if _ASK_NAME.search(text):
            return self._say(f"It's {self.p.name}.")
        if _CONFIRM.search(text) and "?" in text:
            wanted = set().union(*(spoken_times(t) for t in self.p.time_answers)) if self.p.time_answers else set()
            read_back = spoken_times(text)
            if wanted and read_back and not read_back & wanted:  # read back a time this caller never asked for
                return self._say(self._next("time", self.p.time_answers))
            return self._say(self._next("confirm", self.p.confirm_answers))
        if _ASK_TIME.search(text) and self.p.time_answers:
            return self._say(self._time_answer(text))
        if _ASK_SERVICE.search(text):
            return self._say(f"I need {self.p.service_line}.")
        if _OPEN.search(text):
            return self._say(self.p.opening)
        if "?" in text and self.p.time_answers and self.used.get("time", 0) < len(self.p.time_answers):
            return self._say(self._time_answer(text))
        if "?" in text:
            return self._say("Sorry, could you say that again?")
        # A statement with no question (a goodbye, a result): close politely once.
        self.closed = True
        return self._say(self.p.closing)
