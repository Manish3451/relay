"""The rule brain: a front desk written as plain rules. Free, offline, deterministic: the default brain.

It keeps a Frame (what it knows so far) and, at every step, does the first thing still missing:

    book:        service? → day? → check_availability → which slot? → name + phone → find/create contact
                 → read it back ("Shall I book it?") → book_slot → send_confirmation → "Anything else?"
    reschedule:  phone → find contact → find_bookings → which booking? → new day → slot → confirm → reschedule_booking
    cancel:      phone → find contact → find_bookings → which booking? → confirm → cancel_booking
    callback:    when? → phone/name → schedule_callback
    any time:    "a person, please" → transfer_to_human · a question → search_knowledge (answer by quoting it)
                 "wrong number" → end · "sorry?" → say the last line again · "actually, Friday" → start the slot over

It never invents a time: every time it offers comes from a check_availability result in the Frame.
Because it is rules, the same words always get the same answer, which makes the eval repeatable and free.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.core.phones import InvalidPhone, normalize_phone
from app.tools.contract import ToolCall
from app.voice import nlu
from app.voice.brains.base import BrainView, Decision, ToolEvent

MAX_OFFER = 3
REMINDER = re.compile(r"\b(remind|reminder|confirm|confirmation)\b", re.I)


@dataclass
class Frame:
    task: str | None = None  # book | reschedule | cancel | callback | outbound
    service: str | None = None
    day: date | None = None
    part: str | None = None
    time: nlu.TimeAsk | None = None
    offered: list[dict[str, Any]] = field(default_factory=list)
    offered_for: tuple[Any, ...] | None = None  # (service, day, part) the offer answers
    empty_for: tuple[Any, ...] | None = None  # (service, day, part) that had no free slot
    chosen: dict[str, Any] | None = None
    note: str = ""  # said before the next offer: "4:30 isn't open." / "That time was just taken."
    name: str | None = None
    digits: str = ""
    phone: str | None = None
    contact: dict[str, Any] | None = None
    looked_up: bool = False
    confirmed: bool = False
    booking: dict[str, Any] | None = None
    confirmation_sent: bool = False
    bookings: list[dict[str, Any]] | None = None
    target: dict[str, Any] | None = None
    callback_at: datetime | None = None
    callback_done: dict[str, Any] | None = None
    outcome: str | None = None
    answered_info: bool = False
    awaiting: str | None = None
    last_say: str = ""
    tried_caller_number: bool = False

    def slot_key(self) -> tuple[Any, ...]:
        return (self.service, self.day, self.part)

    def reset_slot(self) -> None:
        self.offered, self.offered_for, self.empty_for, self.chosen = [], None, None, None
        self.confirmed, self.note = False, ""


class RuleBrain:
    name = "rules"

    async def decide(self, view: BrainView) -> Decision:
        f: Frame = view.scratch.setdefault("frame", Frame())
        if view.starting:
            decision = self._opening(view, f)
        elif view.step == 0:
            decision = self._read(view, f) or self._next(view, f)
        else:
            decision = self._absorb(view, f) or self._next(view, f)
        if decision.say:
            f.last_say = decision.say
        return decision

    def interrupted(self, scratch: dict[str, Any], heard: str) -> None:
        f: Frame | None = scratch.get("frame")
        if f is not None:
            f.last_say = heard or f.last_say

    # ------------------------------------------------------------ opening line
    def _opening(self, view: BrainView, f: Frame) -> Decision:
        if view.direction == "outbound":
            f.task = "outbound"
            f.awaiting = "outbound"
            if view.contact_id:
                f.contact, f.looked_up = {"id": str(view.contact_id)}, True
            if view.caller_number:
                f.phone = view.caller_number
            about = view.purpose.strip().rstrip(".")
            say = f"I'm calling about {about[:1].lower() + about[1:]}. Is now a good time?" if about \
                else view.spec.greeting
            return Decision(say=say, next_state=_in_flow(view, "greet"))
        f.awaiting = "task"
        return Decision(say=view.spec.greeting, next_state=_in_flow(view, "greet"))

    # ------------------------------------------------------------ step 0: read the caller's words
    def _read(self, view: BrainView, f: Frame) -> Decision | None:
        text = (view.user_text or "").strip()
        if not text:
            return Decision(say="Sorry, I didn't catch that. " + self._reprompt(view, f), understood=False)
        found = nlu.intents(text)
        task_words = found & {"book", "reschedule", "cancel", "callback"}

        if "repeat" in found:
            return Decision(say=f.last_say or view.spec.greeting)
        if "voicemail" in found and view.direction == "outbound":
            about = view.purpose.strip().rstrip(".") or "your account"
            return Decision(say=f"Hi, this is a message about {about}. Please call us back when you can. Goodbye.",
                            end="voicemail")
        if "wrong_number" in found:
            return Decision(say="Sorry for the trouble. Have a good day. Goodbye.", end="wrong_number")
        if "human" in found:
            return self._tool(view, "transfer_to_human", {"reason": "caller asked for a person"})
        if "stop_calling" in found:
            if f.contact and f.contact.get("id"):
                f.awaiting = "stopped"
                return self._tool(view, "update_contact", {"consent_outbound": False})
            return Decision(say="Understood. We won't call you again. Goodbye.", end="no_action")

        ending = ("goodbye" in found or ("no" in found and f.awaiting in ("anything_else", "outbound_more"))) \
            and not task_words and nlu.parse_date(text, self._today(view)) is None
        if ending and f.awaiting != "confirm":
            return Decision(say="Thanks for calling. Goodbye." if view.direction == "inbound"
                            else "Thank you for your time. Goodbye.", end=self._final_outcome(f))

        if f.awaiting == "outbound":
            outbound = self._read_outbound(view, f, text, found)
            if outbound is not None:
                return outbound

        if task_words:
            self._start_task(f, task_words, view)

        progressed = self._read_details(view, f, text, found)

        if f.awaiting == "confirm":
            if "yes" in found and not ("change_of_mind" in found and progressed):
                f.confirmed = True
                progressed = True
            elif "no" in found and not progressed:
                f.awaiting = "change"
                return Decision(say="No problem. What would you like to change?",
                                next_state=_in_flow(view, "collect"))
        if f.awaiting == "anything_else" and "yes" in found and not task_words and not progressed:
            f.awaiting = "task"
            return Decision(say="Sure, what else can I do for you?")
        if f.awaiting == "yes_book" and "yes" in found:
            f.task, f.awaiting = "book", None
            progressed = True

        off_topic = "question" in found and not task_words and not progressed
        if off_topic or (not task_words and not progressed and f.task is None and len(nlu.words(text)) >= 3):
            return self._tool(view, "search_knowledge", {"query": text})
        if f.task is None and progressed:
            f.task = "book"
        if not task_words and not progressed and not (found & {"yes", "no"}):
            return Decision(say="Sorry, I didn't quite get that. " + self._reprompt(view, f), understood=False)
        return None

    def _read_outbound(self, view: BrainView, f: Frame, text: str, found: set[str]) -> Decision | None:
        if found & {"reschedule", "cancel", "callback", "book"}:
            return None  # handled as a normal task below
        if "yes" in found:
            if REMINDER.search(view.purpose):
                return Decision(say="Great, you're all set. Thank you, and goodbye.", end="info_given")
            f.task, f.awaiting = "book", None
            return None
        if "no" in found or re.search(r"\b(busy|bad time|not now|driving)\b", nlu.norm(text)):
            f.task, f.awaiting = "callback", "callback_time"
            return Decision(say="No problem. When would be a better time to call you back?",
                            next_state=_in_flow(view, "collect"))
        return None

    def _start_task(self, f: Frame, task_words: set[str], view: BrainView) -> None:
        new = next(t for t in ("reschedule", "cancel", "callback", "book") if t in task_words)
        if new == "book" and f.task in ("reschedule", "callback") and not f.outcome:
            return  # "book" words are also said while rescheduling ("a new appointment time")
        if new != f.task or f.outcome:
            done_contact = (f.contact, f.looked_up, f.name, f.phone, f.digits)
            fresh = Frame(task=new, outcome=f.outcome, answered_info=f.answered_info, last_say=f.last_say,
                          booking=f.booking, confirmation_sent=f.confirmation_sent)
            fresh.contact, fresh.looked_up, fresh.name, fresh.phone, fresh.digits = done_contact
            fresh.tried_caller_number = f.tried_caller_number
            view.scratch["frame"] = fresh
            f.__dict__.update(fresh.__dict__)

    def _read_details(self, view: BrainView, f: Frame, text: str, found: set[str]) -> bool:
        """Fill the Frame from the words. True if anything new was learned."""
        today = self._today(view)
        progressed = False
        changing = "change_of_mind" in found or f.awaiting == "change"

        service = nlu.match_service(text, view.services)
        if service and service != f.service:
            f.service, progressed = service, True
            f.reset_slot()

        day = nlu.parse_date(text, today)
        part = nlu.parse_part_of_day(text)
        when = nlu.parse_time(text)
        if f.task == "callback" or f.awaiting == "callback_time":
            if when or day:
                f.callback_at = self._callback_time(view, day, when)
                return True

        if day and day != f.day:
            f.day, progressed = day, True
            f.part = part
            f.time = when
            f.reset_slot()
            if changing:
                f.note = ""
        elif part and part != f.part:
            f.part, progressed = part, True
            f.reset_slot()
        if f.awaiting == "reschedule_pick" and f.bookings and not f.target:
            pick = self._pick_booking(view, f.bookings, text, day)
            if pick:
                f.target, progressed = pick, True
                f.day, f.part, f.time = None, None, None
                f.reset_slot()

        if when:
            f.time, progressed = when, True
        if f.offered:
            pick = self._pick_slot(view, f, text, found, when)
            if pick is not None and pick != f.chosen:
                f.chosen, f.confirmed, progressed = pick, False, True
            elif when and pick is None and f.offered_for == f.slot_key():
                f.note = f"{_clock(when.hour, when.minute)} isn't open."
                progressed = True
        elif when and f.offered_for is None:
            f.time = when

        expecting_name = f.awaiting in ("name", "name_phone")
        name = nlu.parse_name(text, expecting=expecting_name and not nlu.phone_digits_simple(text))
        if not name and f.awaiting == "name_phone":
            name = nlu.parse_name(re.split(r"\d|\b(?:and|my)\b", text)[0], expecting=True)
        if name and name != f.name and not (service and name.lower() in service.lower()):
            f.name, progressed = name, True

        if f.awaiting in ("phone", "name_phone") or nlu.mentions_phone(text) or len(nlu.phone_digits_simple(text)) >= 7:
            digits, corrected = nlu.phone_digits(text)
            if digits:
                f.digits = digits if corrected or len(f.digits) >= 10 else f.digits + digits
                f.phone, f.looked_up, f.contact = None, False, None if not f.task == "outbound" else f.contact
                progressed = True
                self._try_phone(f)
        return progressed

    @staticmethod
    def _try_phone(f: Frame) -> None:
        if len(f.digits) < 10:
            return
        candidate = f.digits[-11:] if len(f.digits) == 11 and f.digits.startswith("1") else f.digits
        try:
            f.phone = normalize_phone(candidate if len(candidate) <= 11 else candidate[-10:])
        except InvalidPhone:
            f.digits, f.phone = "", None

    def _pick_slot(self, view: BrainView, f: Frame, text: str, found: set[str],
                   when: nlu.TimeAsk | None) -> dict[str, Any] | None:
        idx = nlu.parse_choice(text)
        if idx is not None and -len(f.offered) <= idx < len(f.offered):
            return f.offered[idx]
        local = [(s, _local(s["starts_at"], view.tz)) for s in f.offered]
        if when:
            for s, t in local:
                if (t.hour, t.minute) == (when.hour, when.minute):
                    return s
            if when.relation == "after":
                later = [s for s, t in local if (t.hour, t.minute) >= (when.hour, when.minute)]
                return later[0] if later else None
            if when.minute == 0:  # "four" offered as 4:30 → the one in that hour
                same_hour = [s for s, t in local if t.hour == when.hour]
                return same_hour[0] if len(same_hour) == 1 else None
            return None
        bare = re.findall(r"\b(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b",
                          nlu.norm(text))
        if bare and not nlu.phone_digits_simple(text)[3:]:
            n = int(bare[0]) if bare[0].isdigit() else nlu.NUMBER_WORDS[bare[0]]
            hits = [s for s, t in local if t.hour % 12 == n % 12]
            if len(hits) == 1:
                return hits[0]
        if "yes" in found and len(f.offered) == 1 and f.awaiting == "slot":
            return f.offered[0]
        return None

    def _pick_booking(self, view: BrainView, bookings: list[dict[str, Any]], text: str,
                      day: date | None) -> dict[str, Any] | None:
        idx = nlu.parse_choice(text)
        if idx is not None and -len(bookings) <= idx < len(bookings):
            return bookings[idx]
        if day:
            same = [b for b in bookings if _local(b["starts_at"], view.tz).date() == day]
            if len(same) == 1:
                return same[0]
        return None

    # ------------------------------------------------------------ later steps: take in tool results
    def _absorb(self, view: BrainView, f: Frame) -> Decision | None:
        for ev in view.results:
            data, ok = ev.result.data, ev.result.ok
            if ev.name == "check_availability":
                self._absorb_slots(view, f, ev)
            elif ev.name in ("find_contact", "create_contact"):
                f.looked_up = True
                contact = data.get("contact") if ok else None
                if contact:
                    f.contact = contact
                    f.name = f.name or contact.get("name") or None
                elif not ok and ev.result.error in ("invalid_phone", "invalid_args"):
                    f.digits, f.phone, f.looked_up = "", None, False
                    f.awaiting = "phone"
                    return Decision(say="That number doesn't look complete. Could you say the whole number, "
                                        "with the area code?", next_state=_in_flow(view, "identify"),
                                    understood=False)
            elif ev.name == "book_slot":
                if ok:
                    f.booking, f.outcome = data.get("booking") or data, "booked"
                elif ev.result.error in ("slot_taken", "invalid_slot", "slot_unavailable"):
                    taken = f.chosen
                    f.offered = [s for s in f.offered if s is not taken and s != taken]
                    f.chosen, f.confirmed, f.offered_for = None, False, None
                    f.note = "Sorry, that time was just taken."
            elif ev.name == "send_confirmation":
                f.confirmation_sent = True  # sent or "logged, not sent": either way, not again
                f.__dict__["confirmation_channel_ok"] = ok
            elif ev.name == "find_bookings":
                f.bookings = list(data.get("bookings") or []) if ok else []
                if len(f.bookings) == 1:
                    f.target = f.bookings[0]
            elif ev.name == "reschedule_booking":
                if ok:
                    f.booking, f.outcome = data.get("booking") or data, "rescheduled"
                elif ev.result.error in ("slot_taken", "invalid_slot", "slot_unavailable"):
                    f.offered = [s for s in f.offered if s != f.chosen]
                    f.chosen, f.confirmed, f.offered_for = None, False, None
                    f.note = "Sorry, that time was just taken."
            elif ev.name == "cancel_booking" and ok:
                f.outcome = "cancelled"
            elif ev.name == "schedule_callback":
                if ok:
                    f.callback_done, f.outcome = data, "callback_scheduled"
                else:
                    f.callback_at = None
                    f.awaiting = "callback_time"
                    nxt = data.get("next_allowed_at")
                    hint = f" The earliest I can call is {_when(_local(nxt, view.tz), view)}." if nxt else ""
                    return Decision(say=f"I can't schedule a call at that time.{hint} What time suits you?",
                                    understood=False)
            elif ev.name == "search_knowledge":
                return self._answer(view, f, ev)
            elif ev.name == "update_contact" and f.awaiting == "stopped":
                return Decision(say="Understood. We won't call you again. Goodbye.", end="no_action")
        return None

    def _absorb_slots(self, view: BrainView, f: Frame, ev: ToolEvent) -> None:
        if not ev.result.ok:
            return
        slots = list(ev.result.data.get("slots") or [])
        if ev.result.data.get("service") and not f.service:
            f.service = ev.result.data["service"]
        key = f.slot_key()
        if not slots:
            f.offered, f.offered_for, f.empty_for = [], key, key
            return
        f.empty_for = None
        local = [(s, _local(s["starts_at"], view.tz)) for s in slots]
        if f.time:
            want = (f.time.hour, f.time.minute)
            exact = [s for s, t in local if (t.hour, t.minute) == want]
            if f.time.relation == "after":
                local = [(s, t) for s, t in local if (t.hour, t.minute) >= want] or local
            elif f.time.relation == "before":
                local = [(s, t) for s, t in local if (t.hour, t.minute) < want] or local
            if exact and f.time.relation == "at":
                f.chosen = exact[0]
            elif f.time.relation == "at":
                f.note = f"{_clock(*want)} isn't open."
                local.sort(key=lambda st: abs((st[1].hour * 60 + st[1].minute) - (want[0] * 60 + want[1])))
                local = sorted(local[:MAX_OFFER], key=lambda st: st[1])
        f.offered = [s for s, _ in _spread(local, MAX_OFFER)]
        if f.chosen and f.chosen not in f.offered:
            f.offered = [f.chosen, *f.offered][:MAX_OFFER]
        f.offered_for = key

    def _answer(self, view: BrainView, f: Frame, ev: ToolEvent) -> Decision:
        hits = ev.result.data.get("hits") or [] if ev.result.ok else []
        follow = self._reprompt(view, f) if f.task else "Is there anything else I can help with?"
        if not hits:
            if not f.task:
                f.awaiting = "anything_else"
            return Decision(say="I'm sorry, I don't have that information. I can take a message or connect you "
                                "with someone. " + follow, next_state=_in_flow(view, "off_topic"))
        quote = _first_sentences(str(hits[0].get("text", "")), 2)
        f.answered_info = True
        if not f.task:
            f.awaiting = "anything_else"
        return Decision(say=f"{quote} {follow}", next_state=_in_flow(view, "off_topic"))

    # ------------------------------------------------------------ what to do next
    def _next(self, view: BrainView, f: Frame) -> Decision:
        if f.task in (None, "outbound"):
            f.awaiting = "task"
            return Decision(say="How can I help you today?", next_state=_in_flow(view, "greet"))
        if f.task == "callback":
            return self._next_callback(view, f)
        if f.task in ("reschedule", "cancel"):
            return self._next_change(view, f)
        return self._next_book(view, f)

    def _next_book(self, view: BrainView, f: Frame) -> Decision:
        if f.booking and f.outcome == "booked":
            return self._after_booking(view, f)
        need_slot = self._need_slot(view, f)
        if need_slot:
            return need_slot
        need_contact = self._need_contact(view, f, create=True)
        if need_contact:
            return need_contact
        if not f.confirmed:
            assert f.chosen is not None
            f.awaiting = "confirm"
            when = _when(_local(f.chosen["starts_at"], view.tz), view)
            return Decision(say=f"To confirm: {self._service_label(f)} {when}, for {f.name or 'you'}, "
                                f"at {_say_phone(f.phone)}. Shall I book it?",
                            next_state=_in_flow(view, "confirm"))
        assert f.chosen is not None and f.contact is not None
        return self._tool(view, "book_slot", {"slot_id": f.chosen["slot_id"], "contact_id": f.contact.get("id")})

    def _after_booking(self, view: BrainView, f: Frame) -> Decision:
        booking = f.booking or {}
        if not f.confirmation_sent and view.spec.after_call.send_confirmation and booking.get("id") \
                and view.state_for("send_confirmation"):
            f.confirmation_sent = True
            return self._tool(view, "send_confirmation", {"booking_id": booking["id"],
                                                          "channel": view.spec.after_call.confirmation_channel})
        f.awaiting = "anything_else"
        when = _when(_local(booking.get("starts_at") or f.chosen["starts_at"], view.tz), view) if (
            booking.get("starts_at") or f.chosen) else ""
        channel = "text" if view.spec.after_call.confirmation_channel == "sms" else "email"
        sent = f" I'll {channel} you a confirmation." if f.confirmation_sent else ""
        return Decision(say=f"Done: you're booked {when}.{sent} Is there anything else I can help with?",
                        next_state=_in_flow(view, "close"))

    def _need_slot(self, view: BrainView, f: Frame) -> Decision | None:
        if f.chosen and f.offered_for == f.slot_key():
            return None
        if f.chosen and f.offered_for is None:
            f.chosen = None
        if not f.service and len(view.services) > 1 and not view.spec.default_service:
            f.awaiting = "service"
            names = ", ".join(view.services[:-1]) + f" or {view.services[-1]}"
            return Decision(say=f"Sure. Which service do you need: {names}?", next_state=_in_flow(view, "collect"))
        if not f.day:
            f.awaiting = "day"
            return Decision(say="What day works best for you?", next_state=_in_flow(view, "collect"))
        if f.empty_for == f.slot_key():
            f.awaiting = "day"
            part = f" {f.part}" if f.part else ""
            return Decision(say=f"I don't have anything open {_day_label(f.day, view)}{part}. Would another day work?",
                            next_state=_in_flow(view, "collect"))
        if f.offered_for != f.slot_key() or not f.offered:
            service = f.service or view.spec.default_service or (view.services[0] if view.services else None)
            return self._tool(view, "check_availability", {"service": service, "date": f.day.isoformat(),
                                                           "part_of_day": f.part})
        if f.chosen:
            return None
        f.awaiting = "slot"
        times = [_clock_dt(_local(s["starts_at"], view.tz)) for s in f.offered]
        listed = times[0] if len(times) == 1 else ", ".join(times[:-1]) + f" or {times[-1]}"
        note, f.note = (f.note + " ") if f.note else "", ""
        ask = "Does that work?" if len(times) == 1 else "Which suits you?"
        return Decision(say=f"{note}I have {listed} {_day_label(f.day, view)}. {ask}",
                        next_state=_in_flow(view, "collect"))

    def _need_contact(self, view: BrainView, f: Frame, create: bool) -> Decision | None:
        if f.contact and f.contact.get("id"):
            return None
        if not f.phone and view.caller_number and not f.tried_caller_number:
            f.tried_caller_number, f.phone = True, view.caller_number
        if not f.phone:
            if not f.name and create:
                f.awaiting = "name_phone"
                return Decision(say="Can I have your name and the best phone number to reach you?",
                                next_state=_in_flow(view, "identify"))
            f.awaiting = "phone"
            if f.digits:
                return Decision(say=f"I have {_group_digits(f.digits)} so far. What are the rest of the digits?",
                                next_state=_in_flow(view, "identify"))
            return Decision(say="And what's the best phone number to reach you?" if create else
                            "Sure. What's the phone number on the booking?", next_state=_in_flow(view, "identify"))
        if not f.looked_up:
            return self._tool(view, "find_contact", {"phone": f.phone})
        if not create:
            f.awaiting = "phone"
            f.phone, f.digits, f.looked_up = None, "", False
            return Decision(say="I can't find a booking under that number. Could you give me the number you booked "
                                "with?", next_state=_in_flow(view, "identify"), understood=False)
        if not f.name:
            f.awaiting = "name"
            return Decision(say="And your name, please?", next_state=_in_flow(view, "identify"))
        return self._tool(view, "create_contact", {"name": f.name, "phone": f.phone})

    def _next_change(self, view: BrainView, f: Frame) -> Decision:
        if f.outcome in ("rescheduled", "cancelled") and f.awaiting not in ("anything_else",):
            f.awaiting = "anything_else"
            if f.outcome == "cancelled":
                return Decision(say="It's cancelled. Is there anything else I can help with?",
                                next_state=_in_flow(view, "close"))
            when = _when(_local((f.booking or {}).get("starts_at") or f.chosen["starts_at"], view.tz), view)
            return Decision(say=f"Done: it's moved to {when}. Is there anything else I can help with?",
                            next_state=_in_flow(view, "close"))
        if f.outcome in ("rescheduled", "cancelled"):
            return Decision(say="Is there anything else I can help with?", next_state=_in_flow(view, "close"))
        need_contact = self._need_contact(view, f, create=False)
        if need_contact:
            return need_contact
        if f.bookings is None:
            return self._tool(view, "find_bookings", {"contact_id": f.contact.get("id") if f.contact else None})
        if not f.bookings:
            f.awaiting = "yes_book"
            f.task = "book" if f.task == "reschedule" else f.task
            return Decision(say="I don't see an upcoming booking under your number. Would you like to make a new one?",
                            next_state=_in_flow(view, "collect"))
        if not f.target:
            f.awaiting = "reschedule_pick"
            options = " or ".join(f"{b.get('service_name') or 'the appointment'} "
                                  f"{_when(_local(b['starts_at'], view.tz), view)}" for b in f.bookings[:3])
            return Decision(say=f"I see {len(f.bookings)} bookings: {options}. Which one?",
                            next_state=_in_flow(view, "collect"))
        old = _when(_local(f.target["starts_at"], view.tz), view)
        label = f.target.get("service_name") or "appointment"
        if f.task == "cancel":
            if not f.confirmed:
                f.awaiting = "confirm"
                return Decision(say=f"You'd like to cancel your {label} {old}. Is that right?",
                                next_state=_in_flow(view, "confirm"))
            return self._tool(view, "cancel_booking", {"booking_id": f.target["id"]})
        if not f.day:
            f.awaiting = "day"
            f.service = f.service or f.target.get("service_name")
            return Decision(say=f"I see your {label} {old}. What day would you like instead?",
                            next_state=_in_flow(view, "collect"))
        f.service = f.service or f.target.get("service_name")
        need_slot = self._need_slot(view, f)
        if need_slot:
            return need_slot
        assert f.chosen is not None
        if not f.confirmed:
            f.awaiting = "confirm"
            new = _when(_local(f.chosen["starts_at"], view.tz), view)
            return Decision(say=f"To confirm: move your {label} from {old} to {new}. Shall I do that?",
                            next_state=_in_flow(view, "confirm"))
        return self._tool(view, "reschedule_booking", {"booking_id": f.target["id"],
                                                       "new_slot_id": f.chosen["slot_id"]})

    def _next_callback(self, view: BrainView, f: Frame) -> Decision:
        if f.callback_done:
            f.awaiting = "anything_else"
            due = f.callback_done.get("due_at") or (f.callback_done.get("scheduled_call") or {}).get("due_at")
            when = _when(_local(due, view.tz), view) if due else (
                _when(f.callback_at.astimezone(view.tz), view) if f.callback_at else "")
            return Decision(say=f"Okay, we'll call you back {when}. Is there anything else?",
                            next_state=_in_flow(view, "close"))
        if not f.callback_at:
            f.awaiting = "callback_time"
            return Decision(say="Sure. When would you like us to call you back?", next_state=_in_flow(view, "collect"))
        need_contact = self._need_contact(view, f, create=True)
        if need_contact:
            return need_contact
        return self._tool(view, "schedule_callback", {"when": f.callback_at.isoformat(),
                                                      "contact_id": f.contact.get("id") if f.contact else None})

    # ------------------------------------------------------------ helpers
    def _tool(self, view: BrainView, name: str, args: dict[str, Any]) -> Decision:
        """Ask for a tool, moving to a state that allows it. If no state allows it, hand over instead."""
        state = view.state if name in view.allowed else view.state_for(name)
        if state is None:
            if name != "transfer_to_human" and (view.state_for("transfer_to_human") or
                                                "transfer_to_human" in view.allowed):
                return self._tool(view, "transfer_to_human", {"reason": f"agent cannot use {name}"})
            return Decision(say="I can't do that over the phone, sorry. Is there anything else I can help with?",
                            understood=True)
        return Decision(tool_calls=[ToolCall(name, args)], next_state=state if state != view.state else None)

    def _reprompt(self, view: BrainView, f: Frame) -> str:
        return {
            "task": "How can I help you today?",
            "service": "Which service do you need?",
            "day": "What day works best for you?",
            "slot": "Which of those times suits you?",
            "name_phone": "Can I have your name and phone number?",
            "name": "What's your name, please?",
            "phone": "What's the best phone number to reach you?",
            "confirm": "Shall I go ahead?",
            "anything_else": "Is there anything else I can help with?",
            "callback_time": "When would you like us to call you back?",
            "reschedule_pick": "Which booking do you mean?",
            "outbound": "Is now a good time?",
        }.get(f.awaiting or "", "How can I help you today?")

    @staticmethod
    def _final_outcome(f: Frame) -> str:
        if f.outcome:
            return f.outcome
        return "info_given" if f.answered_info else "no_action"

    @staticmethod
    def _today(view: BrainView) -> date:
        return view.now.astimezone(view.tz).date()

    def _callback_time(self, view: BrainView, day: date | None, when: nlu.TimeAsk | None) -> datetime:
        """'after 5' → today 17:00 (tomorrow if 5 pm has passed); 'tomorrow' alone → tomorrow 10:00. Business zone."""
        now_local = view.now.astimezone(view.tz)
        hour, minute = (when.hour, when.minute) if when else (10, 0)
        d = day or now_local.date()
        at = datetime(d.year, d.month, d.day, hour, minute, tzinfo=view.tz)
        if at <= now_local:
            at += timedelta(days=1)
        return at

    @staticmethod
    def _service_label(f: Frame) -> str:
        return f"{f.service}" if f.service else "your appointment"


# ---------------------------------------------------------------- formatting (what the agent says)
def _in_flow(view: BrainView, state: str) -> str | None:
    names = {s.name for s in view.spec.flow.states} | {"transfer", "off_topic"}
    if state == "off_topic" and "off_topic" not in {s.name for s in view.spec.flow.states}:
        return None
    return state if state in names and state != view.state else None


def _local(iso: str | datetime, tz: ZoneInfo) -> datetime:
    dt = iso if isinstance(iso, datetime) else datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    return dt.astimezone(tz)


def _clock(hour: int, minute: int) -> str:
    suffix = "am" if hour < 12 else "pm"
    h = hour % 12 or 12
    return f"{h} {suffix}" if minute == 0 else f"{h}:{minute:02d} {suffix}"


def _clock_dt(dt: datetime) -> str:
    return _clock(dt.hour, dt.minute)


def _day_label(d: date, view: BrainView) -> str:
    today = view.now.astimezone(view.tz).date()
    if d == today:
        return "today"
    if d == today + timedelta(days=1):
        return "tomorrow"
    if 0 < (d - today).days < 7:
        return f"on {d.strftime('%A')}"
    return f"on {d.strftime('%A, %B')} {d.day}"


def _when(dt: datetime, view: BrainView) -> str:
    return f"{_day_label(dt.date(), view)} at {_clock_dt(dt)}"


def _say_phone(e164: str | None) -> str:
    if not e164:
        return "your number"
    digits = e164.lstrip("+")
    if e164.startswith("+1") and len(digits) == 11:
        return f"{digits[1:4]} {digits[4:7]} {digits[7:]}"
    return e164


def _group_digits(digits: str) -> str:
    return " ".join(digits[i:i + 3] for i in range(0, min(len(digits), 6), 3)) + (
        f" {digits[6:]}" if len(digits) > 6 else "")


def _spread(items: list[Any], k: int) -> list[Any]:
    """Up to k items spread over the list (first, middle, last), so an offer covers the day, not 9:00/9:30/10:00."""
    if len(items) <= k:
        return items
    step = (len(items) - 1) / (k - 1)
    return [items[round(i * step)] for i in range(k)]


def _first_sentences(text: str, n: int) -> str:
    parts = re.split(r"(?<=[.!?])\s+", " ".join(text.split()))
    return " ".join(parts[:n]).strip()
