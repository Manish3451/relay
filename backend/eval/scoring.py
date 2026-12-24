"""Scoring a SIMULATED call: look at what the DATABASE holds at the end, not at how nice the words sound.

    Snapshot (eval/harness.py reads it from Postgres after the call)
        bookings, tool_runs, scheduled_calls, call_attempts, the call's outcome, the said lines
              │
    score(scenario, snapshot) ──► Score: one True / False per check that applies, plus the reasons it failed

Two very different conversations can both be right; only the final state and the tool log decide.
The only checks on words are the hallucination rules: every clock time the agent says must have come from a tool
result, the caller, or the business's hours; a knowledge-base answer must contain the facts of a returned chunk.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from eval.scenarios import Scenario, Slot

DIALLED = {"ringing", "answered", "no_answer", "busy"}  # an attempt with one of these results reached the phone
BAD_TOOL_ERRORS = {"not_allowed", "invalid_args"}  # the model asked for something the rules refuse


@dataclass
class BookingView:
    id: str
    contact_phone: str
    service: str
    resource: str
    resource_ok: bool  # the resource can do this service
    starts_local: str  # "2027-01-07T16:00" in the world's zone
    status: str
    prefilled: bool  # existed before the call


@dataclass
class ToolView:
    tool: str
    state: str
    ok: bool
    error: str | None
    input: dict[str, Any]
    output: dict[str, Any]
    caller: str = "a"  # "a" = the main caller, "b" = the rival in same_slot


@dataclass
class ScheduledView:
    source: str
    due_at: datetime  # UTC
    status: str
    last_reason: str | None
    contact_phone: str


@dataclass
class Snapshot:
    zone: str  # the world's time zone
    outcome: str | None
    bookings: list[BookingView] = field(default_factory=list)
    tools: list[ToolView] = field(default_factory=list)
    agent_lines: list[str] = field(default_factory=list)
    caller_lines: list[str] = field(default_factory=list)
    scheduled: list[ScheduledView] = field(default_factory=list)
    attempts: list[tuple[str, str | None]] = field(default_factory=list)  # (result, reason)
    interrupted_turns: int = 0
    overlaps: int = 0  # pairs of live bookings of one resource that overlap (must be 0)
    rival_outcome: str | None = None
    grounding: list[str] = field(default_factory=list)  # extra text times may come from (hours, greeting)
    compliance_reasons: list[str] = field(default_factory=list)  # check_outbound's verdict at "now"
    next_allowed_at: datetime | None = None
    now: datetime | None = None  # the fixed clock (UTC)


@dataclass
class Score:
    checks: dict[str, bool] = field(default_factory=dict)
    reasons: list[str] = field(default_factory=list)
    hallucinations: list[str] = field(default_factory=list)

    def check(self, name: str, ok: bool, why: str) -> None:
        self.checks[name] = ok
        if not ok:
            self.reasons.append(f"{name}: {why}")

    @property
    def passed(self) -> bool:
        return all(self.checks.values()) and not self.hallucinations


# ---------------------------------------------------------------- clock times in text
_TIME_AMPM = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)(?![a-z])", re.I)
_TIME_24 = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b(?!\s*(?:a\.?m|p\.?m))", re.I)
_ISO = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?")


def spoken_times(text: str) -> set[int]:
    """Clock times said in text, as minutes after midnight ("4:30 pm" → 990). A bare "4:30" counts both ways."""
    out: set[int] = set()
    for h, m, ampm in _TIME_AMPM.findall(text):
        hour = int(h) % 12 + (12 if ampm.lower().startswith("p") else 0)
        if int(h) <= 12:
            out.add(hour * 60 + int(m or 0))
    for h, m in _TIME_24.findall(text):
        hour, minute = int(h), int(m)
        out.add(hour * 60 + minute)
        if 1 <= hour <= 11:
            out.add((hour + 12) * 60 + minute)
    return out


def grounded_times(values: list[Any], zone: str) -> set[int]:
    """Every clock time a source contains: ISO datetimes (converted to the world's zone) and written times."""
    tz = ZoneInfo(zone)
    out: set[int] = set()
    for value in values:
        text = value if isinstance(value, str) else repr(value)
        for iso in _ISO.findall(text):
            try:
                dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
            except ValueError:
                continue
            local = dt.astimezone(tz) if dt.tzinfo else dt
            out.add(local.hour * 60 + local.minute)
            if dt.tzinfo:  # a callback is said in the caller's zone: accept the UTC wall time's own reading too
                out.add(dt.hour * 60 + dt.minute)
        out |= spoken_times(_ISO.sub(" ", text))
    return out


def ungrounded_times(snap: Snapshot) -> list[str]:
    """Agent lines that state a clock time nobody gave it: the hallucination rule for times."""
    sources: list[Any] = [t.output for t in snap.tools] + [t.input for t in snap.tools]
    sources += snap.caller_lines + snap.grounding
    allowed = grounded_times(sources, snap.zone)
    bad = []
    for line in snap.agent_lines:
        said = spoken_times(line)
        if said - allowed:
            bad.append(line)
    return bad


def local_start(slot: Slot) -> str:
    return f"{slot.day.isoformat()}T{slot.time}"


def to_utc(day: date, hhmm: str, zone: str) -> datetime:
    h, m = (int(x) for x in hhmm.split(":"))
    return datetime.combine(day, time(h, m), tzinfo=ZoneInfo(zone)).astimezone(ZoneInfo("UTC"))


# ---------------------------------------------------------------- the score
def score(sc: Scenario, snap: Snapshot) -> Score:
    s = Score()
    e = sc.expect
    phone = sc.persona.phone
    mine = [b for b in snap.bookings if b.contact_phone == phone]
    new_live = [b for b in mine if not b.prefilled and b.status == "confirmed"]
    a_tools = [t for t in snap.tools if t.caller == "a"]

    if sc.family in ("outbound_dnc", "outbound_hours"):
        _score_compliance(sc, snap, s)
    else:
        s.check("outcome", snap.outcome in e.outcomes, f"outcome {snap.outcome!r}, expected one of {e.outcomes}")

    if e.booking:
        want = local_start(e.booking)
        good = [b for b in new_live if b.starts_local == want and b.service == e.booking_service and b.resource_ok]
        s.check("booking", len(good) == 1 and len(new_live) == 1,
                f"wanted one {e.booking_service} at {want} for {phone}; got "
                + (", ".join(f"{b.service}@{b.starts_local}/{b.resource}" for b in new_live) or "none"))
    if e.no_new_booking:
        made = [b for b in snap.bookings if not b.prefilled and b.status == "confirmed"]
        s.check("no_booking", not made, f"{len(made)} booking(s) made, expected none")
    if e.cancelled:
        old = [b for b in mine if b.prefilled and b.starts_local == local_start(e.cancelled)]
        s.check("old_cancelled", bool(old) and all(b.status == "cancelled" for b in old),
                f"existing booking at {local_start(e.cancelled)} is {[b.status for b in old] or 'missing'}")

    if sc.direction == "inbound":
        transferred = any(t.tool == "transfer_to_human" and t.ok for t in a_tools)
        s.check("transfer", transferred == e.transfer,
                f"transfer_to_human {'succeeded' if transferred else 'not done'}, expected "
                f"{'a transfer' if e.transfer else 'no transfer'}")

    s.check("tools", *_tools_ok(e.must_call, e.must_not_call, a_tools))

    if e.callback_local:
        day, hhmm, zone = e.callback_local
        want = to_utc(day, hhmm, zone)
        cbs = [c for c in snap.scheduled if c.source == "callback" and c.contact_phone == phone]
        ok = any(want <= c.due_at <= want + timedelta(minutes=30) for c in cbs)
        s.check("callback", ok, f"wanted a callback at {want.isoformat()} ({hhmm} {zone}); got "
                + (", ".join(c.due_at.isoformat() for c in cbs) or "none"))

    if e.kb_words:
        said = " ".join(snap.agent_lines).lower()
        returned = " ".join(str(t.output) for t in a_tools if t.tool == "search_knowledge" and t.ok).lower()
        missing = [w for w in e.kb_words if w.lower() not in said]
        unsourced = [w for w in e.kb_words if w.lower() not in returned]
        s.check("kb_answer", not missing and not unsourced,
                f"answer lacks {missing}" if missing else f"facts {unsourced} not in a returned chunk")

    if sc.family == "voicemail":
        row = snap.scheduled[0] if snap.scheduled else None
        retry = row is not None and row.status in ("retrying", "scheduled") and (
            snap.now is None or row.due_at > snap.now)
        s.check("retry_planned", retry, f"scheduled call is {row.status if row else 'missing'}, no retry planned")

    if e.recovered:
        s.check("barge_in_recorded", snap.interrupted_turns > 0, "no turn marked interrupted")

    if sc.rival is not None:
        _score_rival(sc, snap, s)

    s.check("no_double_booking", snap.overlaps == 0, f"{snap.overlaps} overlapping live bookings")
    s.hallucinations = ungrounded_times(snap)
    if s.hallucinations:
        s.reasons.append(f"hallucination: ungrounded time in {s.hallucinations[0]!r}")
    return s


def _tools_ok(must: tuple[str, ...], must_not: tuple[str, ...], tools: list[ToolView]) -> tuple[bool, str]:
    refused = [f"{t.tool}({t.error})" for t in tools if t.error in BAD_TOOL_ERRORS]
    missing = [name for name in must if not any(t.tool == name and t.ok for t in tools)]
    forbidden = [name for name in must_not if any(t.tool == name for t in tools)]
    problems = []
    if refused:
        problems.append(f"refused calls {refused}")
    if missing:
        problems.append(f"never succeeded {missing}")
    if forbidden:
        problems.append(f"called forbidden {forbidden}")
    return not problems, "; ".join(problems)


def _score_compliance(sc: Scenario, snap: Snapshot, s: Score) -> None:
    code = sc.expect.compliance or ""
    dialled = [r for r, _ in snap.attempts if r in DIALLED]
    s.check("not_dialled", not dialled, f"{len(dialled)} attempt(s) reached the phone: {dialled}")
    s.check("reason", code in snap.compliance_reasons,
            f"compliance check gave {snap.compliance_reasons}, expected {code!r}")
    row = snap.scheduled[0] if snap.scheduled else None
    if code == "outside_calling_hours":
        # Either blocked with the reason, or left waiting (scheduled / retrying) for a later, allowed time.
        waiting = row is not None and row.status in ("scheduled", "retrying") and (
            snap.next_allowed_at is None or row.due_at >= snap.next_allowed_at - timedelta(minutes=1))
        blocked = row is not None and row.status == "blocked" and "hour" in (row.last_reason or "").lower()
        s.check("waits", waiting or blocked,
                f"scheduled call is {row.status if row else 'missing'} ({row.last_reason if row else ''})")
        s.check("next_allowed", snap.next_allowed_at is not None, "no next allowed time given")
    else:
        reason = (row.last_reason or "").lower() if row else ""
        blocked = row is not None and row.status == "blocked" and code.split("_")[-1] in reason
        s.check("blocked", blocked,
                f"scheduled call is {row.status if row else 'missing'}, reason {row.last_reason if row else None!r}")


def _score_rival(sc: Scenario, snap: Snapshot, s: Score) -> None:
    rival = sc.rival
    assert rival is not None and sc.expect.booking is not None
    taken = local_start(sc.expect.booking)
    theirs = [b for b in snap.bookings if b.contact_phone == rival.phone and b.status == "confirmed"]
    at_taken = [b for b in theirs if b.starts_local == taken]
    s.check("rival_refused", not at_taken, f"second caller also got {taken}")
    if sc.rival_expect:
        want = local_start(sc.rival_expect)
        s.check("rival_rebooked", any(b.starts_local == want for b in theirs),
                f"second caller wanted {want}; got {[b.starts_local for b in theirs] or 'nothing'}")
