"""Reading what a caller means, with rules (no model): intents, dates, times, phone digits, names, choices.

The rule brain (brains/rules.py) uses these; so do tests and the eval's pretend callers. Every function is pure:
text in, a value out, given an explicit "today" and nothing else, so the same words always mean the same thing.

    "Can someone fix my boiler Thursday afternoon?"   intents {book}  day Thu  part afternoon  service "Boiler repair"
    "Four thirty. My number is 555 0142… sorry, 555 014 2277"   time 16:30   digits "5550142277" (after "sorry")
    "Actually, make it Friday"                        change_of_mind  day Fri
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
WEEKDAY_ALIASES = {"mon": 0, "tue": 1, "tues": 1, "wed": 2, "weds": 2, "thu": 3, "thur": 3, "thurs": 3,
                   "fri": 4, "sat": 5, "sun": 6}
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]
MONTH_ALIASES = {m[:3]: i + 1 for i, m in enumerate(MONTHS)} | {"sept": 9}
NUMBER_WORDS = {"zero": 0, "oh": 0, "o": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
                "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
DIGIT_WORDS = {k: str(v) for k, v in NUMBER_WORDS.items() if v <= 9}
MINUTE_WORDS = {"fifteen": 15, "thirty": 30, "forty five": 45, "forty-five": 45, "o'clock": 0, "oclock": 0,
                "twenty": 20, "ten": 10, "five": 5, "forty": 40, "fifty": 50}
ORDINALS = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "fourth": 3, "4th": 3,
            "last": -1, "earlier": 0, "earliest": 0, "later": -1, "latest": -1}
DAY_ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7,
                "eighth": 8, "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12, "thirteenth": 13,
                "fourteenth": 14, "fifteenth": 15, "sixteenth": 16, "seventeenth": 17, "eighteenth": 18,
                "nineteenth": 19, "twentieth": 20, "thirtieth": 30}

# Words that start a correction: what follows replaces what came before ("0142… sorry, 014 2277").
CORRECTION = re.compile(r"\b(sorry|i mean|no wait|wait|actually|correction|let me start again|scratch that)\b[,.!]?",
                        re.I)
CHANGE_OF_MIND = re.compile(r"\b(actually|instead|rather|change (it|that)|make it|on second thought|"
                            r"different (day|time)|switch (it|to)|can we do|how about|what about)\b", re.I)


def norm(text: str) -> str:
    """Lowercase, curly quotes straightened, dots between digits kept ("4.30"), other punctuation spaced."""
    t = text.lower().replace("’", "'").replace("…", " ")
    return re.sub(r"\s+", " ", t).strip()


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", norm(text))


# ---------------------------------------------------------------- intents
INTENT_PATTERNS: dict[str, re.Pattern[str]] = {
    "human": re.compile(r"\b(human|real person|a person|someone real|operator|receptionist|agent|representative|"
                        r"talk to (someone|somebody|a person|the manager|staff)|speak (to|with) (someone|somebody|"
                        r"a person|a human|the manager|staff)|transfer me|put me through)\b"),
    "callback": re.compile(r"\b(call me back|call back|ring me back|callback|call me (later|tomorrow|after|at|in|"
                           r"on|this)|give me a call)\b"),
    "reschedule": re.compile(r"\b(reschedule|re-schedule|rebook|move (my|the|our) (appointment|booking|visit)|"
                             r"change (my|the|our) (appointment|booking|time|visit)|push (it|my|the) back|"
                             r"another (day|time) for my|can't make (it|my) .*(another|different|move))\b"),
    "change_existing": re.compile(r"\b(need|want|have|like) to (change|move) (it|my|the)\b"),
    "cancel": re.compile(r"\b(cancel|call off|won't be able to make|can't make (it|my))\b"),
    "book": re.compile(r"\b(book|booking|appointment|schedule|reserve|come out|come over|fix|repair|service|"
                       r"visit|slot|available|availability|opening|tune-up|tune up|check-up|checkup|cleaning|"
                       r"consultation|haircut|install|need someone|send someone)\b"),
    "wrong_number": re.compile(r"\b(wrong number|didn't mean to call|dialed by mistake|dialled by mistake|"
                               r"who is this\?? i didn't|not who you think)\b"),
    "goodbye": re.compile(r"\b(bye|goodbye|good bye|that's all|that is all|that's it|nothing else|no thanks|"
                          r"no thank you|i'm good|im good|all set|have a good)\b"),
    "repeat": re.compile(r"^(sorry|pardon|what|huh|come again|say (that|it) again|repeat( that)?|"
                         r"i didn't (catch|hear) (that|you))[?!. ]*$"),
    "stop_calling": re.compile(r"\b(stop calling|don't call|do not call|remove me|take me off|unsubscribe|"
                               r"not interested)\b"),
    "voicemail": re.compile(r"\b(leave (a|your) message|after the (tone|beep)|not available to take your call|"
                            r"voicemail|mailbox)\b"),
}
YES = re.compile(r"\b(yes|yeah|yep|yup|sure|correct|right|that's right|sounds good|perfect|ok|okay|please do|"
                 r"go ahead|do it|book it|confirm|absolutely|that works|works for me|great|fine)\b")
NO = re.compile(r"\b(no|nope|nah|not really|don't|do not|negative|wrong|that's not)\b")
QUESTION_WORDS = re.compile(r"^(what|when|where|how|do you|does|is there|are you|can you tell|which|who|why|"
                            r"will you|do i|is it)\b|\?$")


# The whole turn is only a hello or a line check ("Hello?", "Hi there", "Are you there?"): greet back, don't
# treat it as a turn the agent failed to understand.
HELLO = re.compile(r"^(?:(?:hello|hallo|hi|hiya|hey|namaste|good (?:morning|afternoon|evening))(?: there| ava)?"
                   r"|are you there|can you hear me|is anyone there|is somebody there)"
                   r"(?:[ ,.!?]+(?:hello|hi|hey|are you there|can you hear me))*[ ,.!?]*$")


def intents(text: str) -> set[str]:
    t = norm(text)
    found = {name for name, pattern in INTENT_PATTERNS.items() if pattern.search(t)}
    if YES.search(t) and not NO.match(t):
        found.add("yes")
    if NO.search(t) and not YES.match(t):
        found.add("no")
    if QUESTION_WORDS.search(t):
        found.add("question")
    if CHANGE_OF_MIND.search(t):
        found.add("change_of_mind")
    if HELLO.match(t):
        found.add("hello")
    if "repeat" in found and len(words(t)) > 6:
        found.discard("repeat")
    return found


# ---------------------------------------------------------------- dates
def parse_date(text: str, today: date) -> date | None:
    """The day the caller means, or None. Relative words are read against `today` (in the business's zone)."""
    t = norm(text)
    if re.search(r"\bday after tomorrow\b", t):
        return today + timedelta(days=2)
    if re.search(r"\b(today|this (morning|afternoon|evening)|tonight)\b", t):
        return today
    if re.search(r"\btomorrow\b", t):
        return today + timedelta(days=1)
    if m := re.search(r"\bin (\d+|a|one|two|three|four|five|six|seven) (day|days|week|weeks)\b", t):
        n = 1 if m.group(1) in ("a", "one") else int(m.group(1)) if m.group(1).isdigit() else NUMBER_WORDS[m.group(1)]
        return today + timedelta(days=n * (7 if m.group(2).startswith("week") else 1))
    if m := re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", t):
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    month_names = "|".join(MONTHS + list(MONTH_ALIASES))
    if m := re.search(rf"\b({month_names})\.? (\d{{1,2}})(st|nd|rd|th)?\b", t):
        return _future_date(today, _month(m.group(1)), int(m.group(2)))
    if m := re.search(rf"\b(\d{{1,2}})(st|nd|rd|th)? (of )?({month_names})\b", t):
        return _future_date(today, _month(m.group(4)), int(m.group(1)))
    if m := re.search(r"\bthe (\d{1,2})(st|nd|rd|th)\b|\b(\d{1,2})(st|nd|rd|th)\b", t):
        day_num = int(m.group(1) or m.group(3))
        return _next_day_of_month(today, day_num)
    ordinal_names = "|".join(DAY_ORDINALS)
    if m := re.search(rf"\bthe ({ordinal_names})\b(?! one)", t):
        return _next_day_of_month(today, DAY_ORDINALS[m.group(1)])
    weekday_names = "|".join(WEEKDAYS + list(WEEKDAY_ALIASES))
    if m := re.search(rf"\b(next |this |coming )?({weekday_names})s?\b", t):
        target = WEEKDAYS.index(m.group(2)) if m.group(2) in WEEKDAYS else WEEKDAY_ALIASES[m.group(2)]
        ahead = (target - today.weekday()) % 7
        if ahead == 0 and m.group(1) != "this ":
            ahead = 7  # "Thursday", said on a Thursday, means next week's; today is "today"/"this Thursday"
        return today + timedelta(days=ahead)
    if re.search(r"\bnext week\b", t):
        return today + timedelta(days=7 - today.weekday())  # the Monday of next week
    return None


def _month(name: str) -> int:
    return MONTHS.index(name) + 1 if name in MONTHS else MONTH_ALIASES[name]


def _future_date(today: date, month: int, day: int) -> date | None:
    for year in (today.year, today.year + 1):
        try:
            d = date(year, month, day)
        except ValueError:
            return None
        if d >= today:
            return d
    return None


def _next_day_of_month(today: date, day_num: int) -> date | None:
    if not 1 <= day_num <= 31:
        return None
    year, month = today.year, today.month
    for _ in range(3):
        try:
            d = date(year, month, day_num)
            if d >= today:
                return d
        except ValueError:
            pass
        month, year = (1, year + 1) if month == 12 else (month + 1, year)
    return None


# ---------------------------------------------------------------- part of day and times
GREETING = re.compile(r"\bgood (morning|afternoon|evening|day)\b")


def parse_part_of_day(text: str) -> str | None:
    t = GREETING.sub(" ", norm(text))  # "Good morning, can I come Friday afternoon?" → afternoon
    if re.search(r"\b(morning|before (noon|lunch|midday)|am\b|a\.m\.)", t):
        return "morning"
    if re.search(r"\b(afternoon|after lunch|midday|noon)\b", t):
        return "afternoon"
    if re.search(r"\b(evening|tonight|after work|late in the day)\b", t):
        return "evening"
    return None


@dataclass(frozen=True)
class TimeAsk:
    hour: int  # 0-23
    minute: int
    relation: str = "at"  # at | after | before


TIME_DIGITS = re.compile(r"\b(at |after |before |around |about |by )?(\d{1,2})(?:[:.](\d{2}))?\s*"
                         r"(am|pm|a\.m\.?|p\.m\.?|o'clock|oclock)?(?=\W|$)")
TIME_WORDS = re.compile(r"\b(at |after |before |around |about |by )?(half past|quarter past|quarter to) "
                        r"(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\d{1,2})\b")
TIME_SPOKEN = re.compile(r"\b(at |after |before |around |about |by )?(one|two|three|four|five|six|seven|eight|nine|"
                         r"ten|eleven|twelve)(?: (fifteen|thirty|forty five|forty-five|o'clock|oclock|twenty|forty|"
                         r"fifty|ten|five))?\s*(am|pm|in the morning|in the afternoon|in the evening)?\b")


def _relation(prefix: str | None) -> str:
    p = (prefix or "").strip()
    return "after" if p == "after" else "before" if p in ("before", "by") else "at"


def _hour24(hour: int, ampm: str | None, context: str) -> int:
    """12-hour → 24-hour. Without am/pm, a business guess: 1-7 is afternoon, 8-11 morning, 12 noon."""
    ampm = (ampm or "").replace(".", "")
    if ampm.startswith("p") or "afternoon" in ampm or "evening" in ampm:
        return hour % 12 + 12
    if ampm.startswith("a") or "morning" in ampm:
        return hour % 12
    if hour >= 13:
        return hour
    part = parse_part_of_day(context)
    if part == "morning":
        return hour % 12
    if part in ("afternoon", "evening"):
        return hour % 12 + 12
    return hour + 12 if 1 <= hour <= 7 else hour


def parse_time(text: str) -> TimeAsk | None:
    """An explicit clock time: "4:30", "2 pm", "half past four", "after 5", "noon". None if no time is given.

    Digits that are part of a phone number ("555 014 2277") are not times: a time has at most 2 digits before
    the colon and is either written with a colon/am/pm, or follows "at/after/before".
    """
    t = norm(text)
    if re.search(r"\b(noon|midday)\b", t):
        rel = re.search(r"\b(after|before|by) (noon|midday)\b", t)
        return TimeAsk(12, 0, _relation(rel.group(1) if rel else None))
    if m := TIME_WORDS.search(t):
        base = int(m.group(3)) if m.group(3).isdigit() else NUMBER_WORDS[m.group(3)]
        hour = _hour24(base, None, t)
        if m.group(2) == "half past":
            return TimeAsk(hour, 30, _relation(m.group(1)))
        if m.group(2) == "quarter past":
            return TimeAsk(hour, 15, _relation(m.group(1)))
        return TimeAsk((hour - 1) % 24, 45, _relation(m.group(1)))
    for m in TIME_DIGITS.finditer(t):
        prefix, hour_s, minute_s, ampm = m.group(1), m.group(2), m.group(3), m.group(4)
        if not (prefix or minute_s or ampm):
            continue  # a bare number: a phone digit group or a count, not a time
        start = m.start(2)
        if _inside_digit_run(t, start, m.end()):
            continue
        hour = int(hour_s)
        minute = int(minute_s) if minute_s else 0
        if hour > 23 or minute > 59:
            continue
        return TimeAsk(_hour24(hour, ampm if ampm and "clock" not in ampm else None, t), minute, _relation(prefix))
    if (m := TIME_SPOKEN.search(t)) and len(phone_digits_simple(t)) < 4:  # "five five five, oh one four" is a phone
        if m.group(1) or m.group(4) or (m.group(3) and m.group(3) not in ("five", "ten")):
            hour = NUMBER_WORDS[m.group(2)]
            minute = MINUTE_WORDS.get(m.group(3) or "", 0)
            return TimeAsk(_hour24(hour, m.group(4), t), minute, _relation(m.group(1)))
    return None


def _inside_digit_run(t: str, start: int, end: int) -> bool:
    """True if this number sits among other digit groups (a phone number), e.g. "555 014 2277"."""
    before, after = t[max(0, start - 5):start], t[end:end + 5]
    return bool(re.search(r"\d[\s-]*$", before) or re.match(r"^[\s-]*\d{3}", after))


# ---------------------------------------------------------------- phone digits
DOUBLE = re.compile(r"\b(double|triple) (zero|oh|o|one|two|three|four|five|six|seven|eight|nine|\d)\b")


def phone_digits(text: str) -> tuple[str, bool]:
    """The phone digits in this text, and whether the caller corrected themselves (start over with these).

    Times ("4:30", "2 pm") are removed first so they never become digits.
    "555 0142… sorry, 555 014 2277" → ("5550142277", True)      "five five five, oh one four" → ("555014", False)
    """
    t = norm(text)
    corrected = False
    parts = CORRECTION.split(t)
    if len(parts) > 1:
        tail = parts[-1]
        if _count_digits(tail) >= 3:
            t, corrected = tail, True
    t = re.sub(r"\b\d{1,2}[:.]\d{2}\s*(am|pm)?\b|\b\d{1,2}\s*(am|pm|o'clock)\b", " ", t)
    t = re.sub(r"\b(at|after|before|around) \d{1,2}\b(?!\s*\d)", " ", t)
    t = re.sub(r"\b(the )?\d{1,2}(st|nd|rd|th)\b", " ", t)
    t = DOUBLE.sub(lambda m: " ".join([_digit(m.group(2))] * (2 if m.group(1) == "double" else 3)), t)
    digits = []
    for token in re.findall(r"\+?\d+|[a-z']+", t):
        if token.lstrip("+").isdigit():
            digits.append(token.lstrip("+"))
        elif token in DIGIT_WORDS and token not in ("o",):
            digits.append(DIGIT_WORDS[token])
        elif token == "o" and digits:
            digits.append("0")
    return "".join(digits), corrected


def _digit(word: str) -> str:
    return word if word.isdigit() else DIGIT_WORDS[word]


def _count_digits(text: str) -> int:
    return len(phone_digits_simple(text))


def phone_digits_simple(text: str) -> str:
    t = norm(text)
    out = [tok if tok.isdigit() else DIGIT_WORDS[tok] for tok in re.findall(r"\d+|[a-z]+", t)
           if tok.isdigit() or (tok in DIGIT_WORDS and tok != "o")]
    return "".join(out)


def mentions_phone(text: str) -> bool:
    return bool(re.search(r"\b(number|phone|cell|mobile|reach me|call me at)\b", norm(text)))


# ---------------------------------------------------------------- names
NAME_INTRO = re.compile(r"\b(?:my name is|my name's|name is|name's|this is|i am|i'm|it's|it is|call me)\s+"
                        r"([a-z][a-z'\-]+(?:\s+[a-z][a-z'\-]+){0,2})", re.I)
NOT_NAMES = set("calling looking trying hoping wondering interested here just not good fine okay ok available "
                "free sure sorry the a an about after before at on in for from with your you my booking "
                "appointment please yes no yeah thanks thank it's its it i'm im i this is that's name me hi hello "
                "hey well um uh oh zero one two three four five six seven eight nine double triple".split())


def parse_name(text: str, expecting: bool = False) -> str | None:
    """'I'm Dana Lee' → 'Dana Lee'. When we just asked for a name, a short bare answer ('Dana Lee') counts too."""
    raw = text.strip().rstrip(".!?")
    m = NAME_INTRO.search(raw)
    candidate = m.group(1) if m else (raw if expecting else "")
    tokens = []
    for w in re.split(r"[\s,]+", candidate):
        lw = w.lower().strip(".,!?")
        if not lw or lw in NOT_NAMES or any(ch.isdigit() for ch in lw) or lw in ("and", "my", "number", "phone"):
            break
        tokens.append(lw)
        if len(tokens) == 3:
            break
    if not tokens or (not m and len(tokens) > 3):
        return None
    if not m and len(words(raw)) > 4:
        return None
    return " ".join(t[:1].upper() + t[1:] for t in tokens)


# ---------------------------------------------------------------- choosing from what was offered
def parse_choice(text: str) -> int | None:
    """'the second one' → 1, 'the last one' → -1. None if no ordinal choice was made."""
    t = norm(text)
    for word, idx in ORDINALS.items():
        if re.search(rf"\b(the )?{re.escape(word)}( one| option| slot| time)?\b", t):
            if word in ("first", "second", "third", "fourth", "1st", "2nd", "3rd", "4th", "last") and \
                    not re.search(rf"\b(the )?{word}( one| option| slot| time|$|[.,!])", t):
                continue
            return idx
    if m := re.search(r"\boption (\d|one|two|three)\b", t):
        n = m.group(1)
        return (int(n) if n.isdigit() else NUMBER_WORDS[n]) - 1
    return None


# Words callers use for a service that the service's own name does not contain (all compared as stems;
# a phrase with a space is matched as a phrase).
SYNONYMS: dict[str, set[str]] = {
    "color": {"dye", "tint", "highlight", "balayage", "colour"},
    "cut": {"haircut", "trim", "hair cut"},
    "haircut": {"hair cut", "trim", "cut"},
    "repair": {"fix", "broken", "leak", "leaking", "not working"},
    "clean": {"cleaning", "hygiene"},
    "install": {"installation", "fit", "fitting"},
    "tune": {"tuneup", "tune up", "maintenance", "service", "serviced", "servicing", "check"},
    "ac": {"air conditioning", "air conditioner", "aircon", "a c", "cooling"},
    "consult": {"consultation", "advice"},
    "initial": {"first appointment", "first visit", "first time", "new patient", "assessment", "evaluation"},
    "follow": {"follow up", "followup", "check in", "second visit"},
}
GENERIC = {"service", "general", "appointment", "visit", "standard", "basic", "up", "the", "and", "for"}


def stem(word: str) -> str:
    """A rough English stem, enough to match "coloured" to "Colour" and "repairs" to "Repair"."""
    w = word.lower().replace("colour", "color")
    for suffix in ("ings", "ing", "ed", "es", "s"):
        if len(w) > len(suffix) + 2 and w.endswith(suffix):
            w = w[: -len(suffix)]
            break
    return w


def _key_match(key: str, said: set[str], said_list: list[str], spoken: str) -> float:
    """How well the caller's words cover one word of a service name: 2 direct or a compound ("hair cut" for
    "haircut"), 1.5 a prefix ("hair" for "haircut") or a synonym, 0 not at all."""
    if key in said:
        return 2.0
    if any(a + b == key for a, b in zip(said_list, said_list[1:], strict=False)):
        return 2.0
    if len(key) >= 5 and any(len(w) >= 4 and (key.startswith(w) or w.startswith(key)) for w in said):
        return 1.5
    synonyms = {syn for k, group in SYNONYMS.items() if stem(k) == key for syn in group}
    if any((f" {syn} " in spoken) if " " in syn else (stem(syn) in said) for syn in synonyms):
        return 1.5
    return 0.0


NOT_A_SERVICE = re.compile(r"\b(cut(ting)? (in|you off|off)|cut short)\b")


def match_service(text: str, services: list[str], strong: bool = False) -> str | None:
    """The service the caller names ("my hair coloured" → "Colour"). Each service scores how well the words
    cover ITS name, so "a hair trim" picks Haircut over Beard trim ("hair" matches, "beard" does not).
    strong=True only accepts a service whose every name word is said outright ("haircut", "hair cut"): that
    is the bar for switching away from a service already chosen."""
    text = NOT_A_SERVICE.sub(" ", norm(text))  # "sorry to cut in" is not a haircut
    said_list = [stem(w) for w in words(text)]
    said = set(said_list)
    spoken = " " + " ".join(words(text)) + " "
    best, best_score = None, 0.0
    for name in services:
        keys = [stem(w) for w in words(name) if w not in GENERIC and len(w) >= 2]
        if not keys:
            continue
        scores = [_key_match(k, said, said_list, spoken) for k in keys]
        if not any(scores) or (strong and min(scores) < 2.0):
            continue
        score = sum(scores) / len(keys) + 0.01 * sum(1 for x in scores if x)  # more matched words breaks a tie
        if score > best_score:
            best, best_score = name, score
    return best
