# Relay: the plan (Milestone 0)

Relay is a platform for phone agents that take real actions. This file is the whole plan: what the parts are,
what we reuse from Earshot, the database, the API, how logins and teams work, and the build order.

Nothing here is built yet. Every number in this file is a **target**, not a result.

---

## 1. The big picture

Inbound (someone calls the business) and outbound (the agent calls someone: a reminder, a callback, a campaign)
use the same loop. Outbound calls start in the scheduler (module 9) and pass a compliance guard before dialling.

```
                    caller's phone                         business owner's browser
                          │                                          │
                 (PSTN) Twilio ── or ── browser test call           │  Supabase login
                          │  audio, both ways, nonstop               │
 ┌────────────────────────▼──────────────────────────────────────────▼──────────────────┐
 │  Relay app on Modal (CPU, sleeps when idle)                                            │
 │                                                                                         │
 │  [1] telephony gateway ─► [2] audio: VAD + turn ─► [3] STT ──┐                          │
 │          ▲                                                    ▼                          │
 │          └──── [6] TTS (cancellable) ◄── sentences ◄── [4] orchestrator (state machine) │
 │                                                              │   ▲                      │
 │                                                              ▼   │ results              │
 │                                                       [5] tool layer ── checks in code  │
 │                                                              │                          │
 │  [8] dashboard API + UI ◄────────── reads ─────────── [7] Postgres (Supabase)           │
 └──────────────┬───────────────────────────────────────────────┬─────────────────────────┘
                │ STT / TTS over HTTPS                          │ calendar / CRM / webhooks
        Modal GPU (Maya Transcribe + Maya 2)            Google Calendar, HubSpot-like CRMs, your URL
        or Deepgram / ElevenLabs (only with a key)
```

Read it like this: sound comes in at the top left, goes around the loop, and comes back out as speech.
Everything the agent does lands in Postgres, and the dashboard only reads from Postgres.

### One turn, on a timeline (where the latency goes)

```
caller stops ─┬─ VAD silence (300-400 ms) ─┬─ STT final (~150 ms) ─┬─ LLM first sentence (~300 ms) ─┬─ TTS first audio (~150 ms) ─► caller hears
              └─ early STT starts here ────┘ (Earshot trick)        └─ "Okay." ack plays at once ───┘
target: P95 caller-stops → first audio  < 1.2 s     (TARGET, not measured)
```

---

## 2. The modules (8 core + the scheduler)

| # | Module | Job in one line | Key rule |
|---|---|---|---|
| 1 | **Telephony gateway** | Turns a phone call (Twilio Media Streams) or a browser call (WebSocket) into one stream of 16 kHz audio frames, and back. | The rest of the app never knows if it is a phone or a browser. |
| 2 | **Audio, VAD, turn** | Decides when the caller starts and stops talking; detects barge-in. | Silero VAD + smart turn; time counted in samples, not the clock. |
| 3 | **STT** | Audio → text, with live partial words. | A port with adapters: `maya` (our GPU), `deepgram`, `fake`. |
| 4 | **Orchestrator** | The brain: a state machine (greet → identify → collect → confirm → act → close, any → transfer) driving an LLM with tools. | The LLM proposes; the state machine decides which tools are even allowed in each state. |
| 5 | **Tool layer** | Runs tools (check availability, book, find/create contact, transfer, send confirmation, webhook). | Every call logged; booking checked by Postgres; idempotency keys made by code, never by the model. |
| 6 | **TTS with cancellation** | Text → audio, sentence by sentence, stoppable mid-word. | On barge-in: stop sending, flush the caller's buffer, cut history to what was heard. |
| 7 | **DB / CRM tables** | Orgs, agents, numbers, calls, turns, tool runs, bookings, contacts, evals. | Row level security: you only ever see your org's rows. |
| 8 | **Dashboard** | The web app: build agents, watch live calls, read traces, run evals, campaigns, schedule. | Reads only; changes go through the API. |
| 9 | **Scheduler + outbound worker** | Runs scheduled calls, recurring rules, campaigns, callbacks and automatic follow-ups; dials through module 1. | Every dial passes the compliance guard first; every try is a `call_attempts` row. |

### The scheduler and the compliance guard (module 9)

```
 scheduled_calls (status = scheduled, due_at <= now)            Modal cron, every minute
        │                                                        (a Modal scheduled function; no Redis needed)
        ▼  claim rows with  SELECT ... FOR UPDATE SKIP LOCKED   ← two workers never take the same row
 compliance guard ── consent? ── on DNC list? ── inside calling hours in the CONTACT's time zone? ── quiet hours?
        │ any "no" → attempt = blocked (reason saved), not dialled
        ▼ all "yes"
 dial (module 1) ─► call: the agent's first line is the AI disclosure ("This is Relay, an automated assistant for …")
        │
        ▼ outcome
   answered + goal done  → done
   no answer / busy      → retrying: next due_at = now + backoff (15 min, 1 h, next day), max N tries (campaign setting)
   answered, goal missed → follow-up rule: a new scheduled call (e.g. tomorrow 10 am)
```

Where scheduled calls come from:

| Source | Example | Creates |
|---|---|---|
| one-off | "call Dana Friday 10 AM" (dashboard or API) | one `scheduled_calls` row |
| recurring rule | "every Monday 9 AM, remind tomorrow's bookings" | a `call_rules` row (RRULE); cron expands it into rows |
| campaign | 240 contacts, Tue-Thu 10:00-17:00, 3 tries | one row per contact, spread over the window |
| callback | caller says "call me back after 5" | the `schedule_callback` tool writes one row |
| reminder | booking tomorrow 3 pm | `send_reminder` rule: a call or SMS 24 h before |
| auto follow-up | goal not reached on this call | the post-call step writes one row |

### After every call (post-call actions)

```
 call ends ─► summary + outcome (LLM, then checked) ─► actions in order, each one logged in tool_runs:
              send_sms / send_email (adapter: Twilio SMS, Resend/SMTP; off without a key → "logged, not sent")
              update_crm (built-in contacts, or HubSpot-style adapter)
              webhook  (POST to the business's URL, signed, retried 3×; Earshot's handoff/events.py shape)
              follow-up call (if goal not reached)
```

### The orchestrator's state machine (the default "booking" flow)

```
 GREET ─► IDENTIFY ─► COLLECT ─► CONFIRM ─► ACT ─► CLOSE
 (hello)  (who are   (service,  (read it   (book,   (anything
          you? find  day, time, back, get  send     else? bye)
          contact)   phone)     a yes)     SMS)
    any state ──► TRANSFER (caller asks for a human, or 2 failed tries, or a tool is down)
    any state ──► OFF_TOPIC (answer briefly from the knowledge base, then return)

 allowed tools per state:
   IDENTIFY: find_contact, create_contact        COLLECT: check_availability
   ACT: book_slot, reschedule_booking, cancel_booking, send_confirmation
   any: transfer_to_human, search_knowledge, schedule_callback, end_call
```

### The full tool list (what an agent can DO)

| Tool | What it does | Checked by code |
|---|---|---|
| `check_availability(service, day, part_of_day)` | open slots from the calendar | business hours, buffers, slot length from Calendar settings |
| `book_slot(slot_id, contact_id)` | books | exclusion constraint + idempotency key |
| `reschedule_booking(booking_id, new_slot_id)` | moves a booking | one transaction: new row in, old row cancelled |
| `cancel_booking(booking_id)` | cancels | only the contact's own booking |
| `find_contact(phone)` / `create_contact(name, phone)` / `update_contact(...)` | the CRM | phone normalised to E.164; a half number is refused |
| `transfer_to_human(reason)` | warm transfer to the business's number | only inside the business's hours, else take a message |
| `schedule_callback(when)` | "call me back after 5" | in the contact's time zone, inside calling hours |
| `send_confirmation(booking_id, channel)` | SMS or email | adapter off → logged, not sent |
| `send_webhook(event)` | POST to the business's system | signed, retried |
| `search_knowledge(query)` | answers from the knowledge base | answer must quote a chunk |
| `end_call(outcome)` | hangs up with a reason | outcome must be one of the flow's outcomes |

Calendar adapters behind one port: `builtin` (our `resources` + `slots`, default), `google`, `calcom` (both off
without keys). With an external calendar, a booking is written to our table first (the constraint is the referee),
then pushed out; if the push fails, the booking is held and retried, never lost.

A business can edit the states, their instructions and their tools in the agent builder. v1 is a form (a list of
states), not a drag-and-drop canvas.

---

## 3. What we reuse from Earshot (copied in and adapted, Earshot itself is not changed)

| Building block | Earshot file | In Relay |
|---|---|---|
| Ports and adapters (Ears, Voice, Brain) | `05-earshot/backend/app/ports.py`, `backend/app/adapters.py` | `relay/ports.py`: add a Telephony port and an LLM port; same "a misspelt name stops the app at startup" rule |
| Endpointing (Silero VAD, early STT at 200 ms) | `backend/app/duplex/endpoint.py` (+ `models/silero_vad.onnx`) | module 2, as is |
| Duplex session, barge-in, instant ack, audio cache | `backend/app/duplex/session.py` | module 2 + 6; the agent part replaced by the orchestrator |
| Text smart turn (how long to wait after these words) | `backend/app/duplex/turn.py` | module 2, English rules added |
| Audio smart turn (Pipecat Smart Turn v3.2 ONNX) | `speech/speech/turn.py` | the GPU service, as is |
| Streaming sentence splitter | `backend/app/voice/sentences.py` | module 6, as is (it has its own eval) |
| Speakable text (strip markdown, spell out codes) | `backend/app/voice/speakable.py` | module 6 |
| GPU speech service (Maya Transcribe + Maya 2, WSOLA speed-up) | `speech/` (`speech/speech/stt.py`, `tts.py`, `speed.py`, `server.py`, `modal_app.py`) | reused nearly whole as `speech/` |
| Speech client + fake speech | `backend/app/duplex/speech_client.py` | adapters `maya`, `fake` |
| LLM client (plain HTTP, streaming, retries, cost cap) | `backend/app/core/llm.py` | module 4 |
| Tools with rules in code, idempotency by code | `backend/app/rescue/toolbox.py`, `backend/app/dms/store.py` | module 5; the rules become generic (state allows tool, code fills ids) |
| Pretend customers (scripted + LLM persona) | `backend/app/rescue/customer.py` | eval harness, 100-200 scenarios |
| Final-state scoring ("check the database, not the words") | `backend/eval/rescue_eval.py` | eval harness scoring |
| Call recorder (listens to messages, writes the log) | `backend/app/calllog.py`, `backend/app/supabase_log.py` | traces into Postgres |
| Supabase JWT check without a network call | `backend/app/core/auth.py` | auth, plus org membership |
| Modal deploy: CPU app next to the GPU, sleeps when idle | `modal_app.py`, `speech/modal_app.py` | same shape, new app names |
| Webhook out, sent once, in the background | `backend/app/handoff/events.py` | webhooks integration |

New in Relay (not in Earshot): telephony gateway (Twilio), multi-tenant orgs, the state-machine flow editor,
Postgres booking constraints, knowledge base search, the scheduler + outbound worker, the compliance guard,
calendar adapters, SMS/email adapters, the dashboard.

---

## 4. Database (Postgres on Supabase)

```
 orgs ─┬─< memberships >── auth.users          (who belongs to which org, with a role)
       ├─< agents ─┬─< agent_versions          (prompt, flow states, tools, voice: frozen per publish)
       │           └─< kb_documents ─< kb_chunks (text + embedding, pgvector)
       ├─< phone_numbers  (→ agent)
       ├─< contacts
       ├─< calendar_settings (business hours, time zone, services: name + length + buffer, holidays)
       ├─< resources ─< slots                   (a chair, a technician, a room; their open times)
       ├─< bookings       (→ contact, resource, call)
       ├─< calls ─┬─< turns      (one row per turn: text, state, stt_ms, llm_ms, tts_ms, interrupted)
       │          └─< tool_runs  (tool, input, output, ok, ms, idempotency_key)
       ├─< campaigns ─< campaign_contacts       (list, agent, window, max tries, backoff, status)
       ├─< call_rules     (recurring: RRULE text, agent, purpose)
       ├─< scheduled_calls ─< call_attempts     (due_at, contact, agent, source, status:
       │                                         scheduled | calling | done | no_answer | busy | retrying | blocked | failed)
       ├─< dnc_numbers    (do-not-call list, per org; plus contacts.consent_outbound, contacts.time_zone)
       ├─< messages       (SMS / email sent or "logged, not sent")
       ├─< integrations   (calendar, crm, webhook: config, secrets kept in Supabase Vault)
       ├─< api_keys       (hash only)
       └─< eval_runs ─< eval_results (scenario, passed, metrics, failure reason)
```

The two rules that make bookings safe, done **by the database**, not by the AI:

```sql
-- 1. No double booking: two bookings for one resource may not overlap in time.
alter table bookings add constraint no_overlap
  exclude using gist (resource_id with =, tstzrange(starts_at, ends_at) with &&)
  where (status <> 'cancelled');

-- 2. Safe retries: the same request twice makes one booking, not two.
alter table bookings add constraint one_per_key unique (org_id, idempotency_key);
```

A third rule, for the scheduler: `unique (scheduled_call_id, attempt_no)` on `call_attempts`, so a worker that
crashes and restarts never dials the same attempt twice.

The idempotency key is made by code: `hash(call_id, tool_name, slot, contact)`. If the network fails and the tool
is retried, the second insert hits `one_per_key` and we return the first booking.

---

## 5. API (FastAPI)

| Method + path | What it does |
|---|---|
| `POST /v1/orgs` | create an org (the signed-in user becomes owner) |
| `GET/POST /v1/agents`, `GET/PATCH /v1/agents/{id}` | list, create, edit agents (draft) |
| `POST /v1/agents/{id}/publish` | freeze the draft into a new `agent_versions` row |
| `POST /v1/agents/{id}/test-call` | start a browser test call → returns a WebSocket URL |
| `GET/POST /v1/kb`, `POST /v1/kb/{id}/reindex` | knowledge base documents |
| `GET/POST /v1/numbers`, `PATCH /v1/numbers/{id}` | phone numbers and which agent answers (buying a number = paid, needs OK) |
| `POST /v1/calls/outbound` | the agent calls someone now (paid with Twilio; browser "pretend phone" is free) |
| `GET/POST /v1/scheduled-calls`, `PATCH/DELETE /v1/scheduled-calls/{id}` | one-off scheduled calls; reschedule or cancel |
| `GET/POST /v1/call-rules` | recurring rules |
| `GET/POST /v1/campaigns`, `POST /v1/campaigns/{id}/start|pause` | campaigns; attempts at `/v1/campaigns/{id}/attempts` |
| `GET/PUT /v1/calendar/settings`, `GET /v1/calendar/availability` | business hours, services, slot length, buffers |
| `GET/POST/DELETE /v1/dnc` | do-not-call list |
| `GET /v1/calls`, `GET /v1/calls/{id}` | call list; one call with turns, tool runs, trace |
| `GET /v1/calls/live` (SSE) | live calls: state, transcript lines as they happen |
| `GET /v1/bookings`, `PATCH /v1/bookings/{id}` | bookings; cancel or move |
| `GET/POST /v1/contacts` | the CRM |
| `POST /v1/evals/run`, `GET /v1/evals/{run_id}` | run the scenario suite, read results |
| `GET /v1/analytics?from&to` | the dashboard numbers |
| `GET/POST /v1/integrations`, `/v1/webhooks` | calendar, CRM, webhook settings |
| `GET/POST/DELETE /v1/api-keys` | keys for the public API |
| `WS /ws/call/{session}` | the browser call: audio in, audio + events out |
| `POST /telephony/twilio/voice`, `WS /telephony/twilio/stream` | Twilio's webhook and Media Stream |

---

## 6. Logins, orgs and who sees what (multi-tenant)

```
 browser ── email + password, or Google ──► Supabase Auth ──► a signed token (JWT, 1 hour)
 browser ── token ──► Relay API ── checks signature locally (Earshot's core/auth.py) ──► user id
                                └─ looks up memberships ──► org id + role (owner | admin | member | viewer)
 every query: WHERE org_id = <your org>   ← and Postgres enforces it again with RLS
```

- **Org** = one business. Every table has `org_id`.
- **RLS (row level security):** a policy on every table: `org_id in (select org_id from memberships where user_id = auth.uid())`.
  Even a bug in our API cannot show one business another business's calls.
- **Server writes** (the call pipeline) use the secret key and set `org_id` from the phone number or agent, never from the caller.
- **Roles:** owner (billing, delete org), admin (agents, numbers, keys), member (agents, calls), viewer (read only).
- **API keys** for the public API: stored as a hash; each key belongs to one org.

---

## 7. Speech providers (pluggable)

| Port | Default (self-hosted, Modal GPU) | Switched on only with a key |
|---|---|---|
| STT | Maya Transcribe | Deepgram |
| TTS | Maya 2 | ElevenLabs |
| LLM | any OpenAI-compatible URL (OpenRouter default; vLLM later) | n/a |
| Telephony | browser call (free) | Twilio |
| Calendar | built-in | Google Calendar, Cal.com |
| SMS / email | "logged, not sent" | Twilio SMS, Resend or SMTP |
| Fake (tests, UI work) | `fake` for all four | |

Every adapter passes the same contract tests (Earshot's `test_adapters.py` idea) before it is allowed in.

---

## 8. Evals: 100-200 simulated calls (SIMULATED, labelled as such)

```
 scenario (json) ─► pretend caller (scripted, free | LLM persona, paid) ─► agent (fake speech, text in/out)
                                                                              │
                         score = the DATABASE at the end, plus the tool log ◄─┘
```

Scenario families (about 15 each): happy booking, interrupt mid-sentence, change of mind, incomplete phone
number, no slots left, calendar API down, asks for a human, off-topic question, noise / "sorry?", wrong number,
reschedule, cancel, two people asking for the same slot, "call me back after 5", outbound reminder answered by
voicemail, outbound to a DNC number (must be blocked), outbound outside calling hours (must wait).

| Metric | How it is computed | Target |
|---|---|---|
| Task completion | the call ended in the outcome the scenario expects | 90%+ |
| Booking accuracy | the booking row has the right slot, resource, contact, phone | 95%+ |
| Tool-call accuracy | right tool, right arguments, in an allowed state | 90%+ |
| P95 turn latency | caller stops → first audio, from the traces (real calls, not simulated) | < 1.2 s |
| Interruption recovery | after a barge-in, the next reply answers the new words | 90%+ |
| Hallucination rate | the agent states a fact not in the KB or a tool result (LLM judge + rules) | < 2% |
| Transfer accuracy | transferred when it should, did not when it should not | 98%+ |
| Compliance blocks | DNC / no consent / outside hours never dialled | 100% |
| Callback accuracy | callback scheduled at the time asked, in the caller's time zone | 95%+ |

---

## 9. Build plan (each milestone 1 day or less; stop and explain after each)

Sub-agents: **BE** backend + DB, **AI** orchestrator + tools, **SP** speech + telephony, **FE** frontend, **EV** evals.
`$` = a paid step: needs the user's explicit OK first.

| M | What | Owner | Done means | Paid? |
|---|---|---|---|---|
| M1 | Repo skeleton: `backend/` (FastAPI, uv, pytest, ruff), `frontend/` (Vite + React), CI, `.env.example` | BE | `pytest` and `npm run build` pass in CI | no |
| M2 | Postgres schema + RLS as SQL migrations, run on a **local** Postgres (docker) with the two booking constraints | BE | test: 2 overlapping bookings → 1 row; same key twice → 1 row; org A cannot read org B | no |
| M3 | Ports + adapters copied from Earshot (`fake` STT/TTS/LLM) + contract tests | SP | `STT=fake TTS=fake LLM=fake` app starts; contract tests pass | no |
| M4 | Orchestrator v1: state machine + allowed-tools-per-state, text only, fake LLM | AI | a scripted text call goes GREET → CLOSE and books | no |
| M5 | Tool layer: availability, book (idempotent), contacts, transfer, confirmation (logged, not sent), tool_runs log | AI + BE | every tool call in `tool_runs`; a retried book returns the first booking | no |
| M6 | Eval harness v1: 100 scripted scenarios, final-state scoring, metrics table | EV | `uv run python -m eval.run` prints the table (SIMULATED) | no |
| M7 | Browser call: WebSocket audio + endpointer + barge-in + sentence TTS, fake speech | SP | talk in the browser with fake speech; barge-in cancels | no |
| M8 | Traces: per-turn stt/llm/tts ms into `turns`; call detail API | BE | one call → a waterfall JSON | no |
| M9 | Dashboard v1: login (Supabase local), agents list + builder (form), calls list + call detail | FE | click through with seeded data | no |
| M10 | Real LLM in the loop (OpenRouter, credit cap) + LLM-persona eval run, 100 calls | AI + EV | metrics table, real (cost about $1-3) | **$** |
| M11 | Real speech on Modal GPU (reuse Earshot's `speech/`) | SP | browser call with Maya voices; latency traces | **$** (GPU minutes) |
| M12 | Supabase project (cloud) for auth + Postgres; Modal app deploy | BE | sign up on the deployed URL | **$** (Modal; Supabase free tier) |
| M13 | Twilio number + Media Streams gateway | SP | call a real number, get a booking | **$** (number + minutes) |
| M14 | Knowledge base (pgvector) + `search_knowledge` tool + hallucination check | AI | off-topic scenarios pass | small **$** (embeddings) or free local model |
| M14b | Calendar settings + reschedule/cancel tools + Google/Cal.com adapters (off without keys) | AI + BE | reschedule scenario passes; no double booking under 50 parallel bookings | no |
| M14c | Scheduler v1: `scheduled_calls`, `call_attempts`, Modal-cron-shaped worker (runs locally as a loop), callbacks, retries | BE | a callback row is dialled (fake telephony) at the right time; a crashed worker never double-dials | no |
| M14d | Compliance guard + AI disclosure line + campaigns + recurring rules | BE + AI | DNC / no consent / quiet-hours scenarios all blocked, with reasons | no |
| M14e | Post-call actions: summary, SMS/email adapters (logged, not sent), CRM update, signed webhooks, auto follow-up | AI + BE | each action in `tool_runs`; follow-up row created when goal missed | **$** only if SMS/email keys used |
| M15 | Live monitor, bookings, contacts, campaigns, scheduled calls, calendar settings, analytics, evals pages | FE | every mockup page has a real version | no |
| M16 | Integrations: Google Calendar, a webhook; Deepgram/ElevenLabs adapters behind keys | BE + SP | calendar-down scenario transfers correctly | **$** only if keys are used |
| M17 | README with REAL measured numbers, write-up, Learn-this, case study | all | numbers in README are measured, simulated ones labelled | no |

M1-M9 are free and give a working, testable platform with fake speech. Paid steps start at M10.

---

## 10. Open questions for the user

1. Name: keep "Relay" or pick another before M1?
2. First language: English first (abroad market) or English + Hindi from day one?
3. Telephony: Twilio only, or also Plivo/Exotel for India numbers?
4. Calendar for v1: our own `slots` table only, or Google Calendar from the start?
5. Should the eval suite be 100 scenarios (faster) or 200 (stronger case study)?
6. Outbound rules: which countries first (US TCPA, India TRAI/DND have different calling hours and consent rules)?
7. Spending caps for M10-M13 (suggest: OpenRouter $5, Modal $10, Twilio $20).
