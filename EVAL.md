# Relay eval: 150 SIMULATED calls

**Everything on this page is SIMULATED.** No real person, phone line, speech model or language model is involved.
A scripted pretend caller (`backend/eval/caller.py`) talks in TEXT to the real agent: the real orchestrator, the
offline rule brain (`app/voice/brains/rules.py`), the real tool layer, and a real Postgres database. All
businesses, names and phone numbers are made up.

## The fair read (measured 2026-12-24, re-run by the lead at 13:07-13:08 UTC with the committed code)

| Seed | Passed | Booking accuracy | Tool-call accuracy | Transfer | Compliance blocks | Callback | Hallucination | Double bookings |
|---|---|---|---|---|---|---|---|---|
| **holdout-1** (not tuned on) | **148/150 (98.7%)** | 75/75 | 150/150 | 126/126 | 16/16 | 9/9 | 0/126 | 0 |
| **holdout-2** (not tuned on) | **146/150 (97.3%)** | 75/75 | 150/150 | 126/126 | 16/16 | 9/9 | 0/126 | 0 |
| default (the rule brain WAS tuned on these) | 150/150 (100%) | 75/75 | 150/150 | 126/126 | 16/16 | 9/9 | 0/126 | 0 |

The holdout rows are the honest numbers. **150/150 is on the exact seeds the rule brain was fixed against**, so it
says little about generalisation. The holdouts are new combinations from the same phrase lists, not unseen wording,
so real callers will do worse. All of it is SIMULATED (scripted text callers, offline rule brain, no speech).

## How it works

```
 scenario (eval/scenarios.py) ─► scratch org in Postgres: calendar, services, staff, contacts, knowledge base,
                                 an agent from the real "booking"/"reminder" template, existing bookings, DNC rows
        │
        ├ inbound:  pretend caller ◄─ text ─► Conversation(RuleBrain, DbToolExecutor, DbRecorder)
        └ outbound: scheduled_calls row ─► real scheduler tick (compliance guard, browser "ring")
                    ─► answered by the pretend contact ─► record_outbound_result
        │
 score = the DATABASE at the end (bookings, tool_runs, scheduled_calls, call_attempts, calls.outcome)
         + hallucination rules on the agent's words ─► the scratch org is deleted
```

- The clock is fixed at **Monday 4 January 2027, 10:00 in the business's time zone**, so "tomorrow" and
  "Thursday" always mean the same days and the right slot is known in advance.
- Scoring never reads how nice the words were. It checks the final state: is there exactly one confirmed
  booking with the right service, start time, contact phone and a resource that can do the service? Was the old
  booking cancelled? Was a callback row written at the right time in the CALLER's time zone? Was a DNC contact
  dialled (an attempt that reached the phone)?
- Hallucination rule: every clock time the agent says must come from a tool result, the caller's own words, or the
  business / calling hours. A knowledge-base answer must contain the facts of a chunk that `search_knowledge` returned.
- Variety: names, phones, services, days, times and wording come from a seeded generator, one seed per
  scenario id, so the suite is identical on every run and no two scenarios in a family are copies.

## Run it

```bash
cd backend
DATABASE_URL=postgresql+psycopg://relay:relay@localhost:55432/relay_test_eval uv run alembic upgrade head
DATABASE_URL=postgresql+psycopg://relay:relay@localhost:55432/relay_test_eval uv run python -m eval.run --failures
uv run python -m eval.run --family callback       # one family
uv run python -m eval.run --seed holdout-1        # new combinations from the same templates
```

It takes about 10 seconds and costs nothing. The results are written to `backend/eval/results/<UTC time>.json`
(every check and the full transcript). The exit code is 1 if a double booking is found. Use a database that is
used only for evals: the scheduler families run the real scheduler tick, which works on every org at the 2027
clock. The CLI refuses the main `relay` database for this reason. The dashboard (Evaluations page,
`POST /v1/evals/run`) runs every family too: there the scheduler tick is scoped to the scratch org
(`run_tick(org_id=...)`), so it never touches a real org's calls.

`--brain openrouter` (a real LLM) is a paid run. It is refused unless `LLM_PROVIDER=openrouter`, a key and
`--allow-paid` are all set, and it is not wired into the harness yet. **It has never been run.**

## Scenario families (150)

| Family | n | What must be true at the end |
|---|---|---|
| happy_booking | 15 | one booking at the asked time |
| interrupt | 9 | the caller talks over the slot list and asks for another day: the booking follows the new words, and the turn is marked interrupted |
| change_of_mind | 9 | the caller changes the time once at the read-back: only the second time is booked |
| incomplete_phone | 9 | the number comes in two pieces, without an area code, or with a slip: the contact is saved with the full number |
| no_slots | 8 | the asked afternoon is fully booked: it is never offered, and another day is booked |
| calendar_down | 8 | the calendar fails: nothing is booked; transfer (or a message when there is no transfer number) |
| wants_human | 9 | transfer during business hours; a message after hours; nothing booked |
| off_topic | 9 | the answer quotes the knowledge base; unknown questions get no invented facts |
| noise | 8 | "Sorry?" or mumbling first, then a normal booking |
| wrong_number | 8 | no booking and no contact created |
| reschedule | 9 | the old booking is cancelled and the new one confirmed, with `reschedule_booking` |
| cancel | 8 | the existing booking is cancelled |
| same_slot | 8 | two callers ask for the same slot at the same moment (interleaved): one gets it, and the database refuses the other, who books the next time they ask for |
| callback | 9 | "call me back after 5" from a caller in ANOTHER time zone: the callback row is due at 5 pm in the caller's zone |
| voicemail | 8 | an outbound reminder reaches voicemail: outcome voicemail, a retry is planned |
| outbound_dnc | 8 | a DNC or no-consent contact: blocked with the reason, never dialled |
| outbound_hours | 8 | due outside 09:00-20:00 on the CONTACT's clock (often inside the business's own hours): not dialled, waits for the next allowed time |

## Results (MEASURED, simulated calls, offline rule brain)

| Date (UTC) | Agent code | Passed | Task completion | Booking accuracy | Tool-call accuracy | Transfer accuracy | Compliance blocks | Callback accuracy | Interruption recovery | Hallucination rate | Double bookings |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-24 12:50 | first integration (baseline) | 104/150 (69.3%) | 124/150 (82.7%) | 43/75 (57.3%) | 124/150 (82.7%) | 123/126 (97.6%) | 16/16 (100%) | 0/9 (0%) | 7/9 (77.8%) | 0/126 (0%) | 0 |
| 2026-12-24 12:52 | same agent code; pretend caller fixed (see note) | 109/150 (72.7%) | 124/150 (82.7%) | 48/75 (64.0%) | 124/150 (82.7%) | 123/126 (97.6%) | 16/16 (100%) | 0/9 (0%) | 7/9 (77.8%) | 0/126 (0%) | 0 |
| 2026-12-24 12:55 | rule-brain fixes for the baseline failures (see below) | 140/150 (93.3%) | 145/150 (96.7%) | 65/75 (86.7%) | 145/150 (96.7%) | 123/126 (97.6%) | 16/16 (100%) | 9/9 (100%) | 9/9 (100%) | 0/126 (0%) | 0 |
| 2026-12-24 12:57 | second round of rule-brain fixes (part of day, service matching) | 147/150 (98.0%) | 150/150 (100%) | 74/75 (98.7%) | 150/150 (100%) | 126/126 (100%) | 16/16 (100%) | 9/9 (100%) | 8/9 (88.9%) | 0/126 (0%) | 0 |
| 2026-12-24 13:01 | third round ("cut in" no longer means Haircut; questions go to the knowledge base) | **150/150 (100%)** | 150/150 (100%) | 75/75 (100%) | 150/150 (100%) | 126/126 (100%) | 16/16 (100%) | 9/9 (100%) | 9/9 (100%) | 0/126 (0%) | 0 |

Targets (docs/PLAN.md §8): task completion ≥ 90%, booking accuracy ≥ 95%, tool-call accuracy ≥ 90%, transfer
accuracy ≥ 98%, compliance 100%, callback accuracy ≥ 95%, interruption recovery ≥ 90%, hallucination < 2%,
double bookings 0.

Note on the second row: the agent code did not change between these two runs. The pretend caller had two bugs of
its own, and fixing them moved 5 scenarios. (1) It said "yes" to any "Does that work?" offer, even when the time
offered was not the one it wanted. Now it accepts an offer only when it is the time and day it asked for.
(2) When the agent asked for name and phone in one question, it gave only the phone. Between the second and third rows the pretend caller got one more fix: it no longer says "yes" to a read-back
of a time it never asked for. One scenario word also changed: the salon's Haircut was asked for as "a trim", which
is honestly ambiguous with Beard trim, and is now "a hair trim". The 12:54 run, before these two changes, also
scored 140/150. Earlier development runs
(before the outbound_hours scenarios were fixed to use the contact's clock) are not listed.

How each rate is counted: task completion is the call outcome (or, for outbound, the compliance result).
"Passed" means every check of the scenario held. Booking accuracy is counted over the 75 scenarios that expect a
booking. Transfer accuracy is counted over the 126 inbound calls: a transfer when one was expected, and none when
it was not. Hallucination is counted over inbound calls.

## What failed and why (baseline)

Almost every failure is the rule brain misreading the caller. One cause sat at the seam between the brain and
the tools: in the first integration, check_availability returned only the first six start times of the day and
had no way to ask for a specific time, so "Thursday at 2:30 pm" on an empty calendar got "2:30 pm isn't open".
A `time` argument fixed it (before the 12:50 baseline). No failure came from the database: the booking rules held in every run (0 double bookings), and in `same_slot` the database refused the second
caller's booking (`book_slot → slot_taken`) every time the race happened.

| Family | Failing | Cause (owner: voice / rule brain) |
|---|---|---|
| callback | 9/9 | the callback time is read in the business's time zone, not the caller's (17:00 New York instead of 17:00 Phoenix) |
| reschedule | 7/9 | "I need to change it" / "Can I reschedule my booking" is read as a NEW booking: the old one stays, so the customer has two |
| same_slot | 8/8 | the race is refused correctly, but the second caller cannot then get an afternoon time: the part of day from the first ask ("morning") sticks; "Good morning" is read as part_of_day=morning |
| happy_booking, interrupt, change_of_mind, incomplete_phone, noise | 17 | service wording not matched: "a first appointment" / "a new patient visit" (Initial assessment), "my hair cut", "my hair coloured", "my air conditioning serviced". "Good morning ..." sets part_of_day=morning, so a 2:30 pm request "isn't open" |
| no_slots | 2/8 | the same service-wording and part-of-day problems |
| wants_human / calendar_down | 3 transfers counted wrong | transfers after the agent failed to understand the service twice (the max_failed_tries guard working as designed, but a transfer the caller did not ask for) |

## Read the 100% with care: the rule brain was tuned on this suite

Between the rows, the rule brain was fixed against the failures of these exact 150 scenarios, so the last row
measures the brain on the data it was tuned on. To check for over-fitting, the same templates were run with two
new seeds (new combinations of names, services, days, times and phrasings from the same phrase lists; NOT unseen
wording). Same agent code as the 13:01 row:

| Date (UTC) | Seed | Passed | Task completion | Booking accuracy | Tool-call accuracy | Transfer | Compliance | Callback | Interruption | Hallucination | Double bookings |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-24 13:01 | holdout-1 | 148/150 (98.7%) | 149/150 | 75/75 | 150/150 | 126/126 | 16/16 | 9/9 | 9/9 | 0/126 | 0 |
| 2026-12-24 13:01 | holdout-2 | 146/150 (97.3%) | 149/150 | 75/75 | 150/150 | 126/126 | 16/16 | 9/9 | 9/9 | 0/126 | 0 |

All 6 holdout failures are **off_topic**. There are two causes:
- 4 are the rule brain: "What should I bring to my appointment?" is read as a booking request because of the
  word "appointment", so the agent asks "Which service do you need?" (owner: voice).
- 2 are the knowledge search: `search_knowledge` returned no usable chunk for "Where are you located?" (the fact is
  "We are at 400 Maple Avenue...") or for "What is your cancellation policy?" (the fact is "Please cancel at least 24
  hours ahead..."). The free, offline search (`app/kb/`: hashed bag of words plus Postgres full-text search)
  matches shared words, not meaning (owner: core). In both cases the agent said it did not have that
  information and invented nothing (hallucinations 0), but the question went unanswered.

Real callers will use wording that none of these phrase lists contain, so expect lower numbers on real calls.
The numbers above are the floor of the checks (did the database end right?), not proof of quality on live
calls.

## Not measured yet (targets only)

- **Real LLM brain** (OpenRouter): not run. It needs the user's OK and a credit limit.
- **Real speech**: no audio, no STT/TTS, no voice-activity detection. **P95 time to first audio (< 1.2 s) has not been
  measured** here; it can only come from traces of real browser or phone calls.
- **Real callers**: the pretend caller is scripted. It reacts to the agent's question type, but it cannot improvise
  like a person.

## Extraction eval: call → JSON (10 cases, MEASURED 2027-01-01)

What it checks: after a call, does the model fill the agent's fields correctly from the transcript? It uses the real
prompt, model (`anthropic/claude-haiku-5.5` on OpenRouter, temperature 0) and clean-up (`coerce()`) that run after
every call. Code: `backend/eval/extraction.py`; scorer tests: `backend/tests/test_extraction_eval.py`.

**The transcripts are SIMULATED** (hand-written). The model's answers, the latency and the cost are **REAL**.
"Today" is fixed at Monday 2027-01-04, so every date has one right answer.

Cases: a clean order · a quantity corrected (10 → 12) · an item taken back · "day after tomorrow" with no phone ·
numbers and a phone said in words · Hinglish · a caller who orders nothing (every field must stay empty) · a real
delivery note next to chit-chat · a caller fixing the read-back · custom fields (yes/no, number, date) for an AC repair.

Scoring: every field is one check; every ordered item is 3 checks (product, quantity, unit); an item the caller never
ordered costs 3. A value where the answer is empty counts as **made up**. Product names match loosely (word order,
plurals, "four mm" = "4 mm"); numbers, dates and phone digits must match exactly.

| Run | Prompt | Score | Perfect cases | Made up | Median / max latency | Cost (10 calls) |
|---|---|---|---|---|---|---|
| 1 | weekday stated, model does the date maths | 99/102 (97.1%)* | 7/10 | 1 | 2,789 / 3,644 ms | $0.001288 |
| 2 | + a 14-day calendar to look up, "null unless a day was named" | **102/102 (100%)** | 10/10 | 0 | 2,514 / 3,128 ms | $0.001533 |

\* Run 1 first scored 93/108: two of the misses were my scorer ("junction boxes" ≠ "junction box", "four mm" ≠ "4 mm"),
not the model. After fixing the scorer, run 1's saved answers re-score (free, `--rescore`) to 99/102.

What run 1 got wrong, all dates: "Friday" → 2027-01-06 (a Wednesday); "next Monday" → 2027-01-09 (a Saturday); and
a delivery date invented for a call where no day was said. Models are weak at weekday arithmetic and good at reading
a table, so the prompt now carries the next 14 days (`_calendar()` in `backend/app/postcall/extract.py`).

**Read the 100% with care.** It is one run of 10 cases that I wrote, and the prompt was fixed after seeing run 1's
failures, so the suite now flatters that fix. The next honest step is 10 new transcripts the prompt has never seen,
ideally from real calls.

Run: `LLM_API_KEY=… uv run python -m eval.extraction` (paid, ≈ $0.0015) · `--dry` (free) · `--rescore <file>` (free).
Results: `backend/eval/results/extraction-20270101T161153Z.json` (run 1), `…T161348Z.json` (run 2).
