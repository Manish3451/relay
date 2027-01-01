"""Extraction eval: 10 call transcripts → JSON, scored field by field against what a careful person would write.

    case (transcript + expected JSON) ─► extract() (the REAL prompt, model and coerce() used after every call)
                                       ─► score(): every expected key and every list cell is one check
                                       ─► results/extraction-<UTC>.json + a table on screen

The transcripts are SIMULATED: written by hand to cover the hard parts (a quantity corrected mid-call, an item
taken back, "day after tomorrow", a number said in words, Hinglish, a detail never given). The model's answers,
latency and cost are REAL measurements. "Today" is fixed at Monday 2027-01-04 so dates have one right answer.

Run (PAID, about 10 requests, well under $0.01):
    LLM_API_KEY=… uv run python -m eval.extraction
    uv run python -m eval.extraction --dry   # print the checks only, no requests
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from app.agents.templates import ORDER_FIELDS
from app.schemas.agent_spec import ExtractField

TODAY = date(2027, 1, 4)  # a Monday
TZ = "Asia/Kolkata"
RESULTS = Path(__file__).parent / "results"

SERVICE_FIELDS = [
    ExtractField(name="customer_name", type="text", description="The caller's name"),
    ExtractField(name="issue", type="text", description="What is broken, in a few words"),
    ExtractField(name="urgent", type="yes_no", description="True if the caller says it can't wait"),
    ExtractField(name="budget", type="number", description="The most they want to spend, in rupees"),
    ExtractField(name="visit_date", type="date", description="The day they want the technician"),
    ExtractField(name="phone", type="phone", description="The phone number to reach them"),
]


@dataclass
class Case:
    name: str
    tests: str
    transcript: str
    expected: dict[str, Any]
    fields: list[ExtractField] = field(default_factory=lambda: ORDER_FIELDS)


def _order(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {"customer_name": None, "company": None, "phone": None, "items": [], "delivery_date": None,
                            "delivery_address": None, "notes": None}
    return base | kw


def _item(product: str, quantity: float | None, unit: str | None) -> dict[str, Any]:
    return {"product": product, "quantity": quantity, "unit": unit}


CASES: list[Case] = [
    Case("simple", "a clean order, everything said once", """\
Agent: What would you like to order today?
Caller: Hi, I need 200 metres of 2.5 mm copper wire and 10 modular switch boards.
Agent: 200 metres of 2.5 mm copper wire and 10 modular switch boards. Anything else?
Caller: No that's it.
Agent: Can I have your name and a number to reach you?
Caller: Ravi Kumar, 98450 12345.
Agent: Where should we deliver, and when?
Caller: 14 MG Road, Bangalore. Friday please.
Agent: Great, Ravi. Delivery to 14 MG Road on Friday. Thank you!""",
         _order(customer_name="Ravi Kumar", phone="9845012345",
                items=[_item("2.5 mm copper wire", 200, "metres"), _item("modular switch board", 10, "pieces")],
                delivery_date="2027-01-08", delivery_address="14 MG Road, Bangalore")),
    Case("correction", "a quantity changed mid-call (10 → 12)", """\
Agent: What would you like to order today?
Caller: Ten boxes of 6 amp MCBs.
Agent: Ten boxes of 6 amp MCBs. Anything else?
Caller: Actually make that twelve. And 5 rolls of insulation tape.
Agent: Twelve boxes of 6 amp MCBs and 5 rolls of insulation tape. Your name?
Caller: Meera from Sri Lakshmi Electricals.
Agent: And a phone number?
Caller: 080 4123 9876.
Agent: When do you need it?
Caller: Tomorrow morning, to our shop in Jayanagar 4th block.""",
         _order(customer_name="Meera", company="Sri Lakshmi Electricals", phone="08041239876",
                items=[_item("6 amp MCB", 12, "boxes"), _item("insulation tape", 5, "rolls")],
                delivery_date="2027-01-05", delivery_address="Jayanagar 4th block")),
    Case("removed", "an item taken back (“scratch the conduit”)", """\
Agent: What would you like to order today?
Caller: 50 metres of PVC conduit, 30 junction boxes and 2 ceiling fans.
Agent: Got it. Anything else?
Caller: Hmm, scratch the conduit, I have enough. Just the junction boxes and fans.
Agent: 30 junction boxes and 2 ceiling fans. Your name?
Caller: Arjun.
Agent: Delivery date?
Caller: The 15th.""",
         _order(customer_name="Arjun",
                items=[_item("junction box", 30, "pieces"), _item("ceiling fan", 2, "pieces")],
                delivery_date="2027-01-15")),
    Case("relative_date", "“day after tomorrow”, no phone given", """\
Agent: What would you like to order today?
Caller: Three hundred metres of 1.5 mm wire, red colour.
Agent: 300 metres of 1.5 mm wire in red. Anything else?
Caller: No. Deliver day after tomorrow to Whitefield, Plot 22.
Agent: And your name?
Caller: Sanjay.""",
         _order(customer_name="Sanjay", items=[_item("1.5 mm wire", 300, "metres")],
                delivery_date="2027-01-06", delivery_address="Plot 22, Whitefield")),
    Case("words", "numbers and phone said in words", """\
Agent: What would you like to order today?
Caller: I want twenty five LED bulbs, nine watt, and forty metres of four mm cable.
Agent: 25 nine watt LED bulbs and 40 metres of 4 mm cable. Your number?
Caller: nine eight seven six five four three two one zero.
Agent: And your name?
Caller: Fatima Sheikh.
Agent: When?
Caller: Next Monday.""",
         _order(customer_name="Fatima Sheikh", phone="9876543210",
                items=[_item("9 watt LED bulb", 25, "pieces"), _item("4 mm cable", 40, "metres")],
                delivery_date="2027-01-11")),
    Case("hinglish", "Hinglish, English agent", """\
Agent: What would you like to order today?
Caller: Haan, mujhe 100 meter 2.5 mm wire chahiye, aur 20 piece switch socket.
Agent: 100 metres of 2.5 mm wire and 20 switch sockets. Anything else?
Caller: Bas itna hi. Naam Pooja hai, Pooja Verma.
Agent: Where should we deliver?
Caller: Sector 18 Noida, shop number 7. Kal tak bhej dena.""",
         _order(customer_name="Pooja Verma",
                items=[_item("2.5 mm wire", 100, "metres"), _item("switch socket", 20, "pieces")],
                delivery_date="2027-01-05", delivery_address="Shop number 7, Sector 18, Noida")),
    Case("sparse", "almost nothing given: every unknown must stay empty", """\
Agent: What would you like to order today?
Caller: Do you have earthing wire?
Agent: Yes, we do. How much would you like?
Caller: I'll check with my electrician and call back. Bye.""",
         _order()),
    Case("note", "a real delivery note vs. chit-chat", """\
Agent: What would you like to order today?
Caller: Four distribution boards, the 8 way ones. Please call me before you deliver, the gate is locked.
Agent: Four 8-way distribution boards. Your name and number?
Caller: Thomas, 99001 22334. Nice weather today by the way.
Agent: It is! When do you need them?
Caller: Thursday, to 3 Church Street.""",
         _order(customer_name="Thomas", phone="9900122334", items=[_item("8 way distribution board", 4, "pieces")],
                delivery_date="2027-01-07", delivery_address="3 Church Street", notes="call before delivery")),
    Case("readback_fix", "the caller fixes the read-back (unit and product)", """\
Agent: What would you like to order today?
Caller: Six coils of 1 mm flexible wire and 2 kg of cable clips.
Agent: Six metres of 1 mm flexible wire and 2 kg of cable clips, right?
Caller: No, six coils, not metres. And the clips are the 12 mm ones.
Agent: Sorry: six coils of 1 mm flexible wire and 2 kg of 12 mm cable clips. Your name?
Caller: Kiran Rao, Rao Traders.""",
         _order(customer_name="Kiran Rao", company="Rao Traders",
                items=[_item("1 mm flexible wire", 6, "coils"), _item("12 mm cable clips", 2, "kg")])),
    Case("service", "custom fields: yes/no, number, date (not an order)", """\
Agent: How can I help?
Caller: My AC stopped cooling, it's just blowing warm air. It's really urgent, we have a baby at home.
Agent: I'm sorry to hear that. When can a technician come?
Caller: Today if possible, else tomorrow. I don't want to spend more than fifteen hundred rupees.
Agent: Understood. Your name and number?
Caller: Neha Gupta, 91234 56789.""",
         {"customer_name": "Neha Gupta", "issue": "AC not cooling", "urgent": True, "budget": 1500,
          "visit_date": "2027-01-04", "phone": "9123456789"}, SERVICE_FIELDS),
]

# ---------------------------------------------------------------- scoring
UNITS = {"m": "metres", "meter": "metres", "meters": "metres", "metre": "metres", "mtr": "metres", "piece": "pieces",
         "pcs": "pieces", "pc": "pieces", "nos": "pieces", "box": "boxes", "roll": "rolls", "coil": "coils",
         "kgs": "kg", "kilogram": "kg", "kilograms": "kg", "unit": "pieces", "units": "pieces"}
STOP = {"the", "of", "a", "an", "ones", "one", "and", "to", "number", "no"}


NUMBERS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8",
           "nine": "9", "ten": "10", "twelve": "12"}


def _singular(w: str) -> str:
    if re.search(r"(x|ch|sh|ss)es$", w):
        return w[:-2]  # boxes → box
    return w[:-1] if w.endswith("s") and not w.endswith("ss") else w


def _words(s: Any) -> set[str]:
    text = " ".join(NUMBERS.get(w, w) for w in str(s).lower().split())  # "four mm" == "4 mm"
    text = re.sub(r"(\d)\s*(mm|amp|watt|way)\b", r"\1\2", text)  # "2.5 mm" == "2.5mm"
    return {_singular(w) for w in re.findall(r"[a-z0-9.]+", text) if w not in STOP}


def text_ok(got: Any, want: Any) -> bool:
    """Same meaning, loosely: most of the expected words are there (order, plurals and spacing don't matter)."""
    if want is None or got is None:
        return want is None and got is None
    w, g = _words(want), _words(got)
    return bool(w) and len(w & g) / len(w) >= 0.6


def unit_ok(got: Any, want: Any) -> bool:
    if want is None or got is None:
        return want is None or want == "pieces"  # "10 switch boards" with no unit is fine
    norm = lambda u: UNITS.get(str(u).lower().strip(), str(u).lower().strip())  # noqa: E731
    return norm(got) == norm(want)


def digits(v: Any) -> str:
    return re.sub(r"\D", "", str(v))[-10:] if v is not None else ""


def value_ok(kind: str, got: Any, want: Any) -> bool:
    if kind == "phone":
        return digits(got) == digits(want)
    if kind in ("number", "date", "yes_no"):
        return got == want
    return text_ok(got, want)


def score(fields: list[ExtractField], got: dict[str, Any], want: dict[str, Any]) -> dict[str, Any]:
    """Every scalar field is one check. A list: each expected row is 3 checks (product, quantity, unit), an extra
    row the caller never ordered costs 3. An invented value where the answer is empty counts as a made-up value."""
    checks: list[tuple[str, bool]] = []
    made_up = 0
    for f in fields:
        g, w = got.get(f.name), want.get(f.name)
        if f.type == "list":
            rows = list(g or [])
            for row in w or []:
                best = max(rows, key=lambda r: len(_words(r.get("product")) & _words(row["product"])), default=None)
                if best is None or not text_ok(best.get("product"), row["product"]):
                    checks += [(f"{f.name}.{row['product']}", False)] * 3
                    continue
                rows.remove(best)
                checks += [(f"{f.name}.{row['product']}.product", True),
                           (f"{f.name}.{row['product']}.quantity", best.get("quantity") == row["quantity"]),
                           (f"{f.name}.{row['product']}.unit", unit_ok(best.get("unit"), row["unit"]))]
            for extra in rows:
                checks += [(f"{f.name}.extra:{extra.get('product')}", False)] * 3
                made_up += 1
        else:
            ok = (g is None) if w is None else value_ok(f.type, g, w)
            if w is None and g is not None:
                made_up += 1
            checks.append((f.name, ok))
    right = sum(ok for _, ok in checks)
    return {"right": right, "total": len(checks), "made_up": made_up, "wrong": [k for k, ok in checks if not ok]}


# ---------------------------------------------------------------- run
async def main(dry: bool) -> None:
    from app.postcall.extract import _client, extract

    client = None if dry else _client()
    if not dry and client is None:
        raise SystemExit("LLM_API_KEY is not set: nothing to run (this eval is paid, see the docstring)")
    rows, cost, right, total, made_up = [], 0.0, 0, 0, 0
    for c in CASES:
        if dry:
            s = score(c.fields, c.expected, c.expected)
            print(f"{c.name:14} {s['right']}/{s['total']} checks (expected vs itself)")
            continue
        t0 = time.perf_counter()
        got, usd = await extract(c.fields, c.transcript, TODAY, TZ, client)  # type: ignore[arg-type]
        ms = round((time.perf_counter() - t0) * 1000)
        s = score(c.fields, got, c.expected)
        cost, right, total, made_up = cost + usd, right + s["right"], total + s["total"], made_up + s["made_up"]
        rows.append({"case": c.name, "tests": c.tests, "ms": ms, "cost_usd": usd, **s,
                     "got": got, "expected": c.expected})
        wrong = "  wrong: " + ", ".join(s["wrong"]) if s["wrong"] else ""
        print(f"{c.name:14} {s['right']:>2}/{s['total']:<2} {ms:>5} ms  ${usd:.6f}  made-up {s['made_up']}{wrong}")
    if dry:
        return
    ms_all = sorted(r["ms"] for r in rows)
    summary = {"score": round(right / total, 3), "right": right, "total": total, "made_up": made_up,
               "cases_perfect": sum(r["right"] == r["total"] for r in rows), "cost_usd": round(cost, 6),
               "ms_median": ms_all[len(ms_all) // 2], "ms_max": ms_all[-1], "today": TODAY.isoformat(),
               "note": "transcripts SIMULATED (hand-written); model answers, latency and cost REAL"}
    print(json.dumps(summary, indent=2))
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / f"extraction-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.json"
    out.write_text(json.dumps({"summary": summary, "cases": rows}, indent=2, ensure_ascii=False))
    print(f"saved {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true", help="score expected vs itself, no requests")
    ap.add_argument("--rescore", type=Path, help="score a saved results file again (free: no requests)")
    a = ap.parse_args()
    if a.rescore:
        saved = {r["case"]: r for r in json.loads(a.rescore.read_text())["cases"]}
        tot = [score(c.fields, saved[c.name]["got"], c.expected) for c in CASES]
        print(f"rescored: {sum(t['right'] for t in tot)}/{sum(t['total'] for t in tot)}, "
              f"made-up {sum(t['made_up'] for t in tot)}, wrong: {[w for t in tot for w in t['wrong']]}")
    else:
        asyncio.run(main(a.dry))
