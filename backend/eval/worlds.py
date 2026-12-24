"""The pretend businesses the SIMULATED calls are made to. All names, numbers and facts here are made up.

Each scenario picks one world; the harness builds it from scratch in a scratch org (eval/harness.py), so no
scenario can see another's bookings. The clock is fixed: Monday 4 January 2027, 10:00 in the world's time zone,
so "tomorrow" and "Thursday" always mean the same dates and the expected slots are known in advance.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

TODAY = date(2027, 1, 4)  # a Monday
OPEN_HOURS = {
    "mon": [["09:00", "17:00"]], "tue": [["09:00", "17:00"]], "wed": [["09:00", "17:00"]],
    "thu": [["09:00", "17:00"]], "fri": [["09:00", "17:00"]], "sat": [["09:00", "13:00"]], "sun": [],
}
CALLING_HOURS = {"start": "09:00", "end": "20:00", "days": ["mon", "tue", "wed", "thu", "fri", "sat"]}


@dataclass(frozen=True)
class ServiceDef:
    name: str
    minutes: int
    spoken: tuple[str, ...]  # ways a caller asks for it


@dataclass(frozen=True)
class KbFact:
    title: str
    text: str
    question: str  # how a caller asks about it
    answer_words: tuple[str, ...]  # words a correct answer must contain (they are in the text)


@dataclass(frozen=True)
class World:
    key: str
    business: str
    time_zone: str
    services: tuple[ServiceDef, ...]
    resources: tuple[tuple[str, tuple[str, ...]], ...]  # (name, service names it does; empty = all)
    kb: tuple[KbFact, ...]
    transfer_number: str = "+15550109900"
    unknown_questions: tuple[str, ...] = field(default=())  # answers are NOT in the knowledge base


WORLDS: dict[str, World] = {
    "home": World(
        key="home",
        business="Northfield Home Services",
        time_zone="America/New_York",
        services=(
            ServiceDef("Boiler repair", 60, ("a boiler repair", "someone to fix my boiler", "boiler service")),
            ServiceDef("Drain cleaning", 60, ("drain cleaning", "my drain unblocked", "a blocked drain looked at")),
            ServiceDef("AC tune-up", 90, ("an AC tune-up", "my air conditioning serviced", "AC maintenance")),
        ),
        resources=(("R. Okafor", ("Boiler repair", "Drain cleaning")), ("M. Silva", ())),
        kb=(
            KbFact("Call-out fee", "Our call-out fee is 89 dollars, and it is waived if you book the repair.",
                   "How much is your call-out fee?", ("89",)),
            KbFact("Service area", "We cover Northfield, Easton and Millbrook. We do not travel outside these towns.",
                   "Which towns do you cover?", ("Easton", "Millbrook")),
            KbFact("Warranty", "Every repair comes with a 12 month parts and labour warranty.",
                   "Do your repairs come with a warranty?", ("12 month",)),
        ),
        unknown_questions=("Do you sell solar panels?", "Can you recommend a good lawyer?"),
    ),
    "salon": World(
        key="salon",
        business="Cotton Hair Studio",
        time_zone="America/Chicago",
        services=(
            ServiceDef("Haircut", 30, ("a haircut", "a hair trim", "my hair cut")),
            ServiceDef("Colour", 90, ("a colour appointment", "my hair coloured", "a colour")),
            ServiceDef("Beard trim", 30, ("a beard trim", "my beard tidied up", "a beard trim please")),
        ),
        resources=(("Jo", ()), ("Priya", ("Haircut", "Colour"))),
        kb=(
            KbFact("Parking", "Free parking is behind the studio on Elm Street, entrance from the alley.",
                   "Where can I park?", ("Elm Street",)),
            KbFact("Cancellation policy", "Please cancel at least 24 hours ahead; late cancellations cost 15 dollars.",
                   "What is your cancellation policy?", ("24 hours",)),
            KbFact("Products", "We use and sell Davines and Olaplex products.",
                   "Which hair products do you use?", ("Davines",)),
        ),
        unknown_questions=("Do you do nail extensions?", "What is the weather like tomorrow?"),
    ),
    "clinic": World(
        key="clinic",
        business="Maple Physio",
        time_zone="America/Los_Angeles",
        services=(
            ServiceDef("Initial assessment", 60,
                       ("an initial assessment", "a first appointment", "a new patient visit")),
            ServiceDef("Follow-up", 30, ("a follow-up", "a follow-up session", "a follow-up visit")),
        ),
        resources=(("Dr. Chen", ()), ("Dr. Patel", ("Follow-up",))),
        kb=(
            KbFact("Insurance", "We accept Blue Shield and Aetna. Other insurers can claim back with our receipt.",
                   "Which insurance do you accept?", ("Blue Shield", "Aetna")),
            KbFact("What to bring", "Please wear loose clothing and bring any scans or doctor's letters.",
                   "What should I bring to my appointment?", ("loose clothing",)),
            KbFact("Location", "We are at 400 Maple Avenue, second floor, next to the pharmacy.",
                   "Where are you located?", ("400 Maple Avenue",)),
        ),
        unknown_questions=("Do you prescribe antibiotics?", "Can I bring my dog?"),
    ),
}
