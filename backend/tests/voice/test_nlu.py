"""The rule brain's reading of words: dates, times, phone digits, names, choices, intents, services."""

from __future__ import annotations

from datetime import date

import pytest

from app.voice import nlu

THU = date(2026, 12, 24)  # a Thursday


@pytest.mark.parametrize(("text", "expected"), [
    ("tomorrow", date(2026, 12, 25)),
    ("today please", THU),
    ("day after tomorrow", date(2026, 12, 26)),
    ("next Monday", date(2026, 12, 28)),
    ("Thursday", date(2026, 12, 31)),  # said on a Thursday: next week's
    ("this Thursday", THU),
    ("friday afternoon", date(2026, 12, 25)),
    ("the 5th", date(2027, 1, 5)),
    ("January 7th", date(2027, 1, 7)),
    ("7 January", date(2027, 1, 7)),
    ("2027-01-05", date(2027, 1, 5)),
    ("in 2 days", date(2026, 12, 26)),
    ("in a week", date(2026, 12, 31)),
    ("whenever", None),
])
def test_dates(text: str, expected: date | None) -> None:
    assert nlu.parse_date(text, THU) == expected


@pytest.mark.parametrize(("text", "expected"), [
    ("4:30", (16, 30, "at")),
    ("Four thirty", (16, 30, "at")),
    ("half past four", (16, 30, "at")),
    ("quarter to ten", (9, 45, "at")),
    ("2 pm please", (14, 0, "at")),
    ("at 10", (10, 0, "at")),
    ("after 5", (17, 0, "after")),
    ("before noon", (12, 0, "before")),
    ("9 in the morning", None),  # no am/pm word the regex knows with a bare digit: left to the slot picker
    ("my number is 555 014 2277", None),
    ("five five five, oh one four", None),
])
def test_times(text: str, expected: tuple[int, int, str] | None) -> None:
    got = nlu.parse_time(text)
    assert (got.hour, got.minute, got.relation) == expected if expected else got is None


def test_part_of_day_ignores_greetings() -> None:
    assert nlu.parse_part_of_day("Good morning! Friday afternoon if you can") == "afternoon"
    assert nlu.parse_part_of_day("good evening") is None
    assert nlu.parse_part_of_day("first thing in the morning") == "morning"


@pytest.mark.parametrize(("text", "digits", "corrected"), [
    ("my number is 555 014", "555014", False),
    ("2277", "2277", False),
    ("555 0142… sorry, 555 014 2277", "5550142277", True),
    ("five five five, oh one four, two two seven seven", "5550142277", False),
    ("double five five 014", "555014", False),
    ("call me at 4:30 on 555 222 3333", "5552223333", False),
])
def test_phone_digits(text: str, digits: str, corrected: bool) -> None:
    assert nlu.phone_digits(text) == (digits, corrected)


@pytest.mark.parametrize(("text", "expecting", "name"), [
    ("I'm Dana Lee", False, "Dana Lee"),
    ("my name is Lee Park", False, "Lee Park"),
    ("Dana Lee", True, "Dana Lee"),
    ("It's", True, None),
    ("It's 555 014 2277", True, None),
    ("five five five one two", True, None),
    ("I'm calling to book", False, None),
    ("Dana Lee", False, None),
])
def test_names(text: str, expecting: bool, name: str | None) -> None:
    assert nlu.parse_name(text, expecting=expecting) == name


@pytest.mark.parametrize(("text", "idx"), [
    ("the second one", 1), ("the last one", -1), ("first", 0), ("option 2", 1), ("hmm", None)])
def test_choice(text: str, idx: int | None) -> None:
    assert nlu.parse_choice(text) == idx


@pytest.mark.parametrize(("text", "intent"), [
    ("I need to reschedule my appointment", "reschedule"),
    ("I want to cancel my booking", "cancel"),
    ("can I talk to a real person", "human"),
    ("call me back after 5", "callback"),
    ("sorry, wrong number", "wrong_number"),
    ("sorry?", "repeat"),
    ("please leave a message after the tone", "voicemail"),
    ("stop calling me", "stop_calling"),
    ("actually, make it Friday", "change_of_mind"),
    ("I need to change it", "change_existing"),
])
def test_intents(text: str, intent: str) -> None:
    assert intent in nlu.intents(text)


@pytest.mark.parametrize(("text", "service"), [
    ("fix my boiler", "Boiler repair"),
    ("I need my hair coloured", "Colour"),
    ("first appointment", "Initial assessment"),
    ("new patient visit", "Initial assessment"),
    ("just a trim", "Cut"),
    ("I want to book", None),
])
def test_services(text: str, service: str | None) -> None:
    names = ["Boiler repair", "Colour", "Cut", "Initial assessment", "Follow-up"]
    assert nlu.match_service(text, names) == service


@pytest.mark.parametrize(("text", "service"), [
    ("my air conditioning serviced", "AC tune-up"),
    ("AC maintenance", "AC tune-up"),
    ("my hair cut", "Haircut"),
    ("a hair trim", "Haircut"),  # "hair" covers Haircut; Beard trim's "beard" is not said
    ("beard trim please", "Beard trim"),
    ("I need my hair coloured", "Colour"),
])
def test_services_by_name_coverage(text: str, service: str) -> None:
    assert nlu.match_service(text, ["AC tune-up", "Haircut", "Beard trim", "Colour"]) == service


def test_cutting_in_is_not_a_haircut() -> None:
    services = ["Haircut", "Colour", "Beard trim"]
    assert nlu.match_service("Sorry to cut in, Friday at 1:00 pm please.", services) is None
    assert nlu.match_service("a hair cut please", services) == "Haircut"
    assert nlu.match_service("a trim", services, strong=True) is None  # a synonym is not enough to switch
    assert nlu.match_service("make it a haircut", services, strong=True) == "Haircut"
