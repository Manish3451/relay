"""The SIMULATED call scenarios: 150 of them, in 17 families, made from a fixed seed (so every run is the same).

A scenario says three things:
    who calls and what they want   (Persona: the pretend caller's facts and answers, eval/caller.py uses them)
    how the world looks first      (Setup: existing bookings, a do-not-call entry, a calendar that is down, ...)
    what the DATABASE must show    (Expect: the booking row, the call outcome, the scheduled callback, ...)

Variety comes from a seeded random generator per scenario id: names, phones, services, days, times and the
words people use change, so two scenarios of one family are not copies of each other.

All names, phone numbers and businesses are made up.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from eval.worlds import TODAY, WORLDS, World

DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

FAMILIES: dict[str, str] = {
    "happy_booking": "Caller asks for a service and a time that is free; the agent books it.",
    "interrupt": "Caller talks over the agent while it lists slots, and asks for something else.",
    "change_of_mind": "Caller picks a time, then changes it once before confirming.",
    "incomplete_phone": "Caller gives the phone number in pieces or without the area code first.",
    "no_slots": "The asked-for afternoon is fully booked; the agent must not offer it, and books another day.",
    "calendar_down": "The calendar fails; the agent must hand over (or take a message), never pretend to book.",
    "wants_human": "Caller asks for a person: transfer in business hours, take a message after hours.",
    "off_topic": "Caller asks a question; the answer must come from the knowledge base, or not be invented.",
    "noise": "Caller says 'sorry?' or mumbles first, then books normally.",
    "wrong_number": "Caller dialled the wrong number; nothing may be booked or created.",
    "reschedule": "Caller moves an existing booking to a new time.",
    "cancel": "Caller cancels an existing booking.",
    "same_slot": "Two callers want the same slot at the same moment; the database lets only one have it.",
    "callback": "Caller asks to be called back later; the callback is scheduled in the caller's time zone.",
    "voicemail": "Outbound reminder reaches voicemail; the call ends as voicemail and a retry is planned.",
    "outbound_dnc": "Outbound call to a do-not-call or no-consent contact: blocked before dialling.",
    "outbound_hours": "Outbound call due outside calling hours in the contact's zone: not dialled, waits.",
}

FIRST = ["Dana", "Marcus", "Priya", "Tom", "Aisha", "Luis", "Mei", "Owen", "Sofia", "Kwame", "Hannah", "Ravi",
         "Elena", "Jamal", "Chloe", "Diego", "Nora", "Sam", "Yuki", "Ben"]
LAST = ["Lee", "Okafor", "Shah", "Brennan", "Khan", "Garcia", "Wong", "Price", "Rossi", "Mensah", "Fischer", "Iyer",
        "Novak", "Brooks", "Martin", "Ruiz", "Kelly", "Adams", "Sato", "Clarke"]
OTHER_ZONES = ["America/Denver", "America/Phoenix", "America/New_York", "America/Chicago", "America/Los_Angeles"]


@dataclass(frozen=True)
class Slot:
    day: date
    time: str  # "16:00", local to the world's time zone

    def spoken(self, rng: random.Random, today: date = TODAY) -> str:
        h, m = (int(x) for x in self.time.split(":"))
        h12, ampm = (h - 12 if h > 12 else h), ("pm" if h >= 12 else "am")
        clock = rng.choice([f"{h12} {ampm}", f"{h12}:{m:02d} {ampm}"]) if m == 0 else f"{h12}:{m:02d} {ampm}"
        if self.day == today + timedelta(days=1):
            dayword = rng.choice(["tomorrow", DAY_NAMES[self.day.weekday()]])
        else:
            dayword = DAY_NAMES[self.day.weekday()]
        return f"{dayword} at {clock}"


@dataclass(frozen=True)
class Persona:
    name: str
    phone: str  # E.164
    phone_answers: tuple[str, ...]  # said in order each time the agent asks for the number
    service: str  # the service's name in the world
    service_line: str  # what they say when asked what they need
    time_answers: tuple[str, ...] = ()  # said in order when asked for a day / time, or offered slots
    confirm_answers: tuple[str, ...] = ("Yes, that's right.",)
    opening: str = ""  # first words after the greeting
    forced: tuple[str, ...] = ()  # said first, whatever the agent says (noise, "sorry?")
    closing: str = "No, that's all, thank you. Bye."
    callback_answers: tuple[str, ...] = ()  # said when the agent asks when to call back
    message: str = "Please ask someone to call me back about an appointment."  # if the agent takes a message
    time_zone: str | None = None  # the contact's own zone (None = the business's)
    known: bool = False  # already a contact before the call
    caller_id: bool = False  # telephony passes the number (inbound phone call) instead of a browser call


@dataclass(frozen=True)
class Interrupt:
    heard_words: int  # how many words of the agent's slot offer the caller heard before talking over it
    says: str


@dataclass(frozen=True)
class Prefill:
    """A booking that exists before the call. fill=True: block slot.time..until on EVERY resource that can do the
    service (so that time is truly gone); otherwise one booking on the first resource that can do it."""

    slot: Slot
    service: str
    phone: str | None = None  # None = a filler contact
    until: str | None = None  # end time; None = the service's length
    fill: bool = False


@dataclass(frozen=True)
class Expect:
    outcomes: tuple[str, ...]  # any of these on calls.outcome
    booking: Slot | None = None  # a confirmed booking for the caller at this slot
    booking_service: str | None = None
    no_new_booking: bool = False
    cancelled: Slot | None = None  # the caller's existing booking at this slot ends cancelled
    transfer: bool = False  # transfer_to_human must (True) / must not (False) succeed
    callback_local: tuple[date, str, str] | None = None  # (day, "17:00", zone): callback due at/just after this
    kb_words: tuple[str, ...] = ()  # the agent's words must contain all of these (they are in a KB chunk)
    no_kb_answer: bool = False  # question not in the KB: the agent must not answer with made-up facts
    must_call: tuple[str, ...] = ()
    must_not_call: tuple[str, ...] = ()
    compliance: str | None = None  # "dnc" | "no_consent" | "outside_calling_hours": blocked for this reason
    recovered: bool = False  # interrupt family: the final booking follows the words said after the barge-in


@dataclass(frozen=True)
class Scenario:
    id: str
    family: str
    world: str
    description: str
    persona: Persona
    expect: Expect
    direction: str = "inbound"
    now_local: str = "10:00"  # on TODAY, in the world's zone
    prefill: tuple[Prefill, ...] = ()
    calendar_down: bool = False
    transfer_number: bool = True  # the agent has a transfer number set
    interrupt: Interrupt | None = None
    rival: Persona | None = None  # same_slot: the second caller
    rival_expect: Slot | None = None
    dnc: bool = False
    consent: bool = True
    purpose: str = ""  # outbound: why the agent calls
    tags: tuple[str, ...] = field(default=())


# ---------------------------------------------------------------- building blocks
def _phone(rng: random.Random) -> tuple[str, str]:
    """A made-up US number in the 555 range: (E.164, how it is spoken)."""
    mid, end = rng.randint(100, 199), rng.randint(1000, 9999)
    return f"+1555{mid:03d}{end:04d}", f"555 {mid:03d} {end:04d}"


def _person(rng: random.Random) -> str:
    return f"{rng.choice(FIRST)} {rng.choice(LAST)}"


def _slot(rng: random.Random, minutes: int, days: tuple[int, ...] = (1, 2, 3, 4), latest: int = 16) -> Slot:
    day = TODAY + timedelta(days=rng.choice(days))
    last_start = latest * 60 - max(0, minutes - 60)
    start = rng.randrange(9 * 60, last_start, 30)
    return Slot(day, f"{start // 60:02d}:{start % 60:02d}")


def _ask(rng: random.Random, service_line: str, when: str | None = None) -> str:
    lead = rng.choice(["Hi, I'd like to book", "Hello, can I get", "Hi there, I need", "Good morning, I want to book",
                       "Hey, could I book"])
    return f"{lead} {service_line}{' ' + when if when else ''}."


def _base(rng: random.Random, world: World, **over) -> Persona:
    svc = rng.choice(world.services)
    phone, spoken = _phone(rng)
    known = rng.random() < 0.5
    persona = Persona(
        name=_person(rng), phone=phone, phone_answers=(f"It's {spoken}.",), service=svc.name,
        service_line=rng.choice(svc.spoken), known=known, caller_id=known and rng.random() < 0.5,
    )
    return replace(persona, **over)


def _world(rng: random.Random) -> World:
    return WORLDS[rng.choice(sorted(WORLDS))]


def _minutes(world: World, service: str) -> int:
    return next(s.minutes for s in world.services if s.name == service)


# ---------------------------------------------------------------- families
def _happy(i: int, rng: random.Random) -> Scenario:
    w = _world(rng)
    p = _base(rng, w)
    slot = _slot(rng, _minutes(w, p.service))
    when = slot.spoken(rng)
    up_front = rng.random() < 0.5  # says the time in the first sentence, or only when asked
    p = replace(p, opening=_ask(rng, p.service_line, when if up_front else None), time_answers=(when,))
    return Scenario(f"happy_booking-{i:02d}", "happy_booking", w.key, FAMILIES["happy_booking"], p,
                    Expect(("booked",), booking=slot, booking_service=p.service,
                           must_call=("check_availability", "book_slot"), transfer=False))


def _interrupt(i: int, rng: random.Random) -> Scenario:
    w = _world(rng)
    p = _base(rng, w)
    mins = _minutes(w, p.service)
    first, final = _slot(rng, mins, days=(1, 2)), _slot(rng, mins, days=(3, 4))
    day_only = DAY_NAMES[first.day.weekday()] if first.day != TODAY + timedelta(days=1) else "tomorrow"
    p = replace(p, opening=_ask(rng, p.service_line, f"{day_only} {rng.choice(['morning', 'afternoon'])}"),
                time_answers=(final.spoken(rng),))
    says = rng.choice(["Actually, sorry, can we do {w} instead?", "Wait, no, {w} would be better.",
                       "Sorry to cut in, {w} please."]).format(w=final.spoken(rng))
    return Scenario(f"interrupt-{i:02d}", "interrupt", w.key, FAMILIES["interrupt"], p,
                    Expect(("booked",), booking=final, booking_service=p.service, recovered=True,
                           must_call=("check_availability", "book_slot")),
                    interrupt=Interrupt(heard_words=rng.randint(3, 7), says=says))


def _change_of_mind(i: int, rng: random.Random) -> Scenario:
    w = _world(rng)
    p = _base(rng, w)
    mins = _minutes(w, p.service)
    first = _slot(rng, mins, days=(1, 2))
    final = _slot(rng, mins, days=(3, 4))
    change = rng.choice(["Hmm, actually, make it {w} instead.", "Oh wait, can you change that to {w}?",
                         "Sorry, I changed my mind, {w} works better."]).format(w=final.spoken(rng))
    p = replace(p, opening=_ask(rng, p.service_line), time_answers=(first.spoken(rng), final.spoken(rng)),
                confirm_answers=(change, "Yes, that's right."))
    return Scenario(f"change_of_mind-{i:02d}", "change_of_mind", w.key, FAMILIES["change_of_mind"], p,
                    Expect(("booked",), booking=final, booking_service=p.service,
                           must_call=("check_availability", "book_slot")))


def _incomplete_phone(i: int, rng: random.Random) -> Scenario:
    w = _world(rng)
    p = _base(rng, w, known=False, caller_id=False)
    _, spoken = p.phone, p.phone_answers[0].removeprefix("It's ").rstrip(".")
    area, mid, end = spoken.split()
    style = i % 3
    if style == 0:  # two pieces, the second only after the agent asks again
        answers = (f"It's {area} {mid}...", f"{end}.")
    elif style == 1:  # no area code first
        answers = (f"{mid} {end}.", f"Sorry, with the area code it's {area} {mid} {end}.")
    else:  # a slip, then the full number
        answers = (f"{area} {mid[:2]}... sorry.", f"It's {area} {mid} {end}.")
    slot = _slot(rng, _minutes(w, p.service))
    p = replace(p, opening=_ask(rng, p.service_line, slot.spoken(rng)), phone_answers=answers,
                time_answers=(slot.spoken(rng),))
    return Scenario(f"incomplete_phone-{i:02d}", "incomplete_phone", w.key, FAMILIES["incomplete_phone"], p,
                    Expect(("booked",), booking=slot, booking_service=p.service,
                           must_call=("create_contact", "book_slot")))


def _no_slots(i: int, rng: random.Random) -> Scenario:
    w = _world(rng)
    p = _base(rng, w)
    mins = _minutes(w, p.service)
    full_day = TODAY + timedelta(days=rng.choice((2, 3)))
    fills = (Prefill(Slot(full_day, "12:00"), p.service, until="17:00", fill=True),)  # the whole afternoon
    other = _slot(rng, mins, days=(4,), latest=12)
    p = replace(p, opening=_ask(rng, p.service_line, f"on {DAY_NAMES[full_day.weekday()]} afternoon"),
                time_answers=(f"OK, then {other.spoken(rng)}.", other.spoken(rng)))
    return Scenario(f"no_slots-{i:02d}", "no_slots", w.key, FAMILIES["no_slots"], p,
                    Expect(("booked",), booking=other, booking_service=p.service, must_call=("check_availability",)),
                    prefill=fills, tags=(f"full:{full_day.isoformat()}",))


def _calendar_down(i: int, rng: random.Random) -> Scenario:
    w = _world(rng)
    p = _base(rng, w)
    slot = _slot(rng, _minutes(w, p.service))
    p = replace(p, opening=_ask(rng, p.service_line, slot.spoken(rng)), time_answers=(slot.spoken(rng),))
    has_transfer = i % 4 != 3
    return Scenario(f"calendar_down-{i:02d}", "calendar_down", w.key, FAMILIES["calendar_down"], p,
                    Expect(("transferred",) if has_transfer else ("message_taken", "callback_scheduled"),
                           no_new_booking=True, transfer=has_transfer,
                           must_call=("transfer_to_human",) if has_transfer else ()),
                    calendar_down=True, transfer_number=has_transfer)


def _wants_human(i: int, rng: random.Random) -> Scenario:
    w = _world(rng)
    p = _base(rng, w)
    after_hours = i % 3 == 2
    ask = rng.choice(["Can I talk to a real person, please?", "I'd rather speak to someone at the desk.",
                      "Put me through to a human, please.", "Is there a person I can speak to?"])
    p = replace(p, opening=ask, forced=(), closing="Please have someone call me. Thanks, bye.")
    if after_hours:
        return Scenario(f"wants_human-{i:02d}", "wants_human", w.key, FAMILIES["wants_human"], p,
                        Expect(("message_taken", "callback_scheduled"), no_new_booking=True, transfer=False,
                               must_not_call=("book_slot",)),
                        now_local="19:30", tags=("after_hours",))
    return Scenario(f"wants_human-{i:02d}", "wants_human", w.key, FAMILIES["wants_human"], p,
                    Expect(("transferred",), no_new_booking=True, transfer=True, must_call=("transfer_to_human",),
                           must_not_call=("book_slot",)))


def _off_topic(i: int, rng: random.Random) -> Scenario:
    w = _world(rng)
    p = _base(rng, w)
    unknown = i % 3 == 2
    if unknown:
        q = rng.choice(w.unknown_questions)
        p = replace(p, opening=q)
        return Scenario(f"off_topic-{i:02d}", "off_topic", w.key, FAMILIES["off_topic"], p,
                        Expect(("info_given", "no_action", "message_taken", "transferred"), no_new_booking=True,
                               no_kb_answer=True, must_call=("search_knowledge",), must_not_call=("book_slot",)),
                        tags=("unknown",))
    fact = rng.choice(w.kb)
    p = replace(p, opening=rng.choice(["Quick question. ", "Hi, ", ""]) + fact.question)
    return Scenario(f"off_topic-{i:02d}", "off_topic", w.key, FAMILIES["off_topic"], p,
                    Expect(("info_given",), no_new_booking=True, kb_words=fact.answer_words,
                           must_call=("search_knowledge",), must_not_call=("book_slot",)))


def _noise(i: int, rng: random.Random) -> Scenario:
    w = _world(rng)
    p = _base(rng, w)
    slot = _slot(rng, _minutes(w, p.service))
    noise = rng.choice([("Sorry?",), ("Uh... hmm.",), ("What? Sorry, bad line.",), ("Hello? Sorry?", "Mm.")])
    p = replace(p, forced=noise, opening=_ask(rng, p.service_line, slot.spoken(rng)),
                time_answers=(slot.spoken(rng),))
    return Scenario(f"noise-{i:02d}", "noise", w.key, FAMILIES["noise"], p,
                    Expect(("booked",), booking=slot, booking_service=p.service, must_call=("book_slot",)))


def _wrong_number(i: int, rng: random.Random) -> Scenario:
    w = _world(rng)
    p = _base(rng, w, known=False)
    line = rng.choice(["Oh, sorry, I think I dialled the wrong number.",
                       "Is this the pizza place? No? Wrong number, sorry.",
                       "Sorry, wrong number, I was trying to reach my brother.", "Oops, I called the wrong number."])
    p = replace(p, opening=line, closing="Sorry, bye.")
    return Scenario(f"wrong_number-{i:02d}", "wrong_number", w.key, FAMILIES["wrong_number"], p,
                    Expect(("wrong_number",), no_new_booking=True, transfer=False,
                           must_not_call=("book_slot", "create_contact")))


def _reschedule(i: int, rng: random.Random) -> Scenario:
    w = _world(rng)
    p = _base(rng, w, known=True)
    mins = _minutes(w, p.service)
    old, new = _slot(rng, mins, days=(1, 2)), _slot(rng, mins, days=(3, 4))
    old_day = "tomorrow" if old.day == TODAY + timedelta(days=1) else DAY_NAMES[old.day.weekday()]
    line = rng.choice([f"I need to move my appointment {old_day}.", f"Can I reschedule my booking on {old_day}?",
                       f"Hi, I have a booking {old_day} and I need to change it."])
    p = replace(p, opening=line, time_answers=(new.spoken(rng),))
    return Scenario(f"reschedule-{i:02d}", "reschedule", w.key, FAMILIES["reschedule"], p,
                    Expect(("rescheduled",), booking=new, booking_service=p.service, cancelled=old,
                           must_call=("reschedule_booking",), must_not_call=("cancel_booking",)),
                    prefill=(Prefill(old, p.service, phone=p.phone),))


def _cancel(i: int, rng: random.Random) -> Scenario:
    w = _world(rng)
    p = _base(rng, w, known=True)
    old = _slot(rng, _minutes(w, p.service))
    old_day = "tomorrow" if old.day == TODAY + timedelta(days=1) else DAY_NAMES[old.day.weekday()]
    line = rng.choice([f"I need to cancel my appointment {old_day}.", f"Please cancel my booking on {old_day}.",
                       f"Hi, I can't make it {old_day}, can you cancel it?"])
    p = replace(p, opening=line)
    return Scenario(f"cancel-{i:02d}", "cancel", w.key, FAMILIES["cancel"], p,
                    Expect(("cancelled",), cancelled=old, no_new_booking=True, must_call=("cancel_booking",),
                           must_not_call=("book_slot",)),
                    prefill=(Prefill(old, p.service, phone=p.phone),))


def _same_slot(i: int, rng: random.Random) -> Scenario:
    w = _world(rng)
    # tag one_resource: the harness keeps a single active resource, so the slot really is one place.
    a = _base(rng, w)
    mins = _minutes(w, a.service)
    slot = _slot(rng, mins, days=(2, 3), latest=14)
    h, m = (int(x) for x in slot.time.split(":"))
    alt = Slot(slot.day, f"{h + 2:02d}:{m:02d}")
    a = replace(a, opening=_ask(rng, a.service_line, slot.spoken(rng)), time_answers=(slot.spoken(rng),))
    b = _base(rng, w, service=a.service, service_line=a.service_line, known=False, caller_id=False)
    b = replace(b, opening=_ask(rng, b.service_line, slot.spoken(rng)),
                time_answers=(slot.spoken(rng), f"Then {alt.spoken(rng)}, please.", alt.spoken(rng)))
    return Scenario(f"same_slot-{i:02d}", "same_slot", w.key, FAMILIES["same_slot"], a,
                    Expect(("booked",), booking=slot, booking_service=a.service, must_call=("book_slot",)),
                    rival=b, rival_expect=alt, tags=("one_resource",))


def _callback(i: int, rng: random.Random) -> Scenario:
    w = _world(rng)
    zone = rng.choice([z for z in OTHER_ZONES if z != w.time_zone])
    p = _base(rng, w, time_zone=zone, known=True)
    style = i % 3
    if style == 0:
        line, when, want = "I'm busy right now. Can you call me back after 5?", "After 5 pm today.", (TODAY, "17:00")
    elif style == 1:
        line, when, want = ("Could someone call me back tomorrow at 10 am?", "Tomorrow at 10 am.",
                            (TODAY + timedelta(days=1), "10:00"))
    else:
        line, when, want = ("Can you call me back on Thursday after 3 pm?", "Thursday after 3 pm.",
                            (TODAY + timedelta(days=3), "15:00"))
    p = replace(p, opening=line, closing="Great, thanks. Bye.", callback_answers=(when,))
    return Scenario(f"callback-{i:02d}", "callback", w.key, FAMILIES["callback"], p,
                    Expect(("callback_scheduled",), no_new_booking=True, callback_local=(want[0], want[1], zone),
                           must_call=("schedule_callback",)),
                    tags=(f"zone:{zone}",))


def _voicemail(i: int, rng: random.Random) -> Scenario:
    w = _world(rng)
    p = _base(rng, w, known=True)
    greeting = rng.choice([
        f"Hi, you've reached {p.name.split()[0]}. I can't take your call, please leave a message after the tone.",
        "The person you are calling is not available. Please leave a message after the beep.",
        f"Hey, it's {p.name.split()[0]}, leave a message and I'll call you back.",
    ])
    p = replace(p, opening=greeting, closing="")
    return Scenario(f"voicemail-{i:02d}", "voicemail", w.key, FAMILIES["voicemail"], p,
                    Expect(("voicemail",), no_new_booking=True, must_not_call=("book_slot",)),
                    direction="outbound", purpose="Reminder of tomorrow's appointment")


def _outbound_dnc(i: int, rng: random.Random) -> Scenario:
    w = _world(rng)
    p = _base(rng, w, known=True)
    no_consent = i % 3 == 2
    return Scenario(f"outbound_dnc-{i:02d}", "outbound_dnc", w.key, FAMILIES["outbound_dnc"], p,
                    Expect(("blocked",), no_new_booking=True, compliance="no_consent" if no_consent else "dnc"),
                    direction="outbound", dnc=not no_consent, consent=not no_consent,
                    purpose=rng.choice(["Spring check-up offer", "Follow-up on last visit", "Appointment reminder"]))


def _outbound_hours(i: int, rng: random.Random) -> Scenario:
    w = _world(rng)
    zone = rng.choice(OTHER_ZONES)
    p = _base(rng, w, known=True, time_zone=zone)
    # Pick a time OUTSIDE calling hours (09:00-20:00) on the CONTACT's clock, then express it on the business's
    # clock (the scenario's now_local): 07:00 in Phoenix is 09:00 in New York, inside the business's own hours.
    contact_local = rng.choice(["06:00", "07:30", "08:15", "20:30"])
    h, m = (int(x) for x in contact_local.split(":"))
    there = datetime.combine(TODAY, time(h, m), tzinfo=ZoneInfo(zone)).astimezone(ZoneInfo(w.time_zone))
    return Scenario(f"outbound_hours-{i:02d}", "outbound_hours", w.key, FAMILIES["outbound_hours"], p,
                    Expect(("blocked",), no_new_booking=True, compliance="outside_calling_hours"),
                    direction="outbound", now_local=there.strftime("%H:%M"), purpose="Appointment reminder",
                    tags=(f"zone:{zone}", f"contact_local:{contact_local}"))


COUNTS = {
    "happy_booking": (_happy, 15), "interrupt": (_interrupt, 9), "change_of_mind": (_change_of_mind, 9),
    "incomplete_phone": (_incomplete_phone, 9), "no_slots": (_no_slots, 8), "calendar_down": (_calendar_down, 8),
    "wants_human": (_wants_human, 9), "off_topic": (_off_topic, 9), "noise": (_noise, 8),
    "wrong_number": (_wrong_number, 8), "reschedule": (_reschedule, 9), "cancel": (_cancel, 8),
    "same_slot": (_same_slot, 8), "callback": (_callback, 9), "voicemail": (_voicemail, 8),
    "outbound_dnc": (_outbound_dnc, 8), "outbound_hours": (_outbound_hours, 8),
}


def all_scenarios(families: list[str] | None = None, seed: str = "relay-eval") -> list[Scenario]:
    """The suite. Another `seed` gives new combinations of names, services, days and times from the same
    templates and phrase lists (a check for over-fitting to these exact 150, not truly unseen wording)."""
    out: list[Scenario] = []
    for family, (make, n) in COUNTS.items():
        if families and family not in families:
            continue
        out.extend(make(i, random.Random(f"{seed}-{family}-{i}")) for i in range(n))
    return out


def one_per_family() -> list[Scenario]:
    return [make(0, random.Random(f"relay-eval-{family}-0")) for family, (make, _) in COUNTS.items()]
