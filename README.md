# Relay

**Problem:** businesses miss phone calls, and the voice bots that do answer often take actions nobody checks
(double bookings, half phone numbers, invented times).
**What it is:** a generic platform where any business builds a phone agent that answers, books, reschedules,
cancels, calls back, runs reminder campaigns and hands over to a person. Every action goes through a tool layer
that the backend checks (Postgres refuses a double booking), and every turn is traced with its latency.

```
 caller (browser test call, or Twilio when switched on)
   │ audio
   ▼
 VAD + turn ─► STT ─► orchestrator (state machine) ─► tool layer ─► Postgres (bookings, calls, turns, tool_runs)
   ▲                     │ brain: offline rules (default) or an LLM          │ constraints + RLS
   └──── TTS ◄── sentences ◄──┘                                              ▼
                                                 dashboard (React) reads it all through /v1
 scheduler (every minute) ─► compliance guard (consent, DNC, calling hours) ─► dial ─► same loop, outbound
```

## Results (measured 2026-12-24, all SIMULATED)

150 scripted text calls against the real orchestrator, offline rule brain, real tools and real Postgres. Details,
method and failures are in [EVAL.md](EVAL.md).

| Seed | Passed | Booking accuracy | Compliance blocks | Callback | Hallucination | Double bookings |
|---|---|---|---|---|---|---|
| holdout-1 (fair read) | 148/150 | 75/75 | 16/16 | 9/9 | 0/126 | 0 |
| holdout-2 (fair read) | 146/150 | 75/75 | 16/16 | 9/9 | 0/126 | 0 |
| default seeds (the rule brain was tuned on these) | 150/150 | 75/75 | 16/16 | 9/9 | 0/126 | 0 |

**Not measured yet:** real speech latency (the P95 < 1.2 s to first audio is a TARGET), a real LLM brain, real
phone calls. Those need paid services and the owner's OK.

Tests: 244 pytest tests pass (core 37, actions/scheduler 70, voice 119, evals 13, database rules 5) against a real
Postgres; ruff clean; frontend `tsc`, ESLint and `vite build` clean.

## Run it locally (free, offline)

```bash
docker run -d --name relay-pg -e POSTGRES_USER=relay -e POSTGRES_PASSWORD=relay -e POSTGRES_DB=relay \
  -p 55432:5432 pgvector/pgvector:pg16
cd backend && cp ../.env.example .env && uv sync
uv run alembic upgrade head && uv run python -m app.seed       # a demo workspace (fictional contacts)
(cd ../frontend && npm ci && npm run build && cp -R dist ../backend/static)
uv run uvicorn app.main:app --port 8030
```

Open http://localhost:8030 (UI) and http://localhost:8030/api/docs (API). With `AUTH_MODE=dev` there is no login.
For UI work: `cd frontend && npm run dev` (Vite on http://localhost:5180, proxies the API to 8030).

- Tests: `cd backend && uv run pytest -q` (needs a `relay_test` database in the container:
  `docker exec relay-pg psql -U relay -c "create database relay_test"`).
- Evals: `DATABASE_URL=postgresql+psycopg://relay:relay@localhost:55432/relay_test_eval uv run python -m eval.run`
  (create and migrate that database first; the CLI refuses the main database).
- Scheduler: `uv run python -m app.scheduler.worker --loop`, or `SCHEDULER_IN_APP=true` to run it inside the app.

Deploy: [docs/DEPLOY.md](docs/DEPLOY.md) (Modal + Supabase). Architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
API shapes: [docs/CONTRACTS.md](docs/CONTRACTS.md).

## What works, page by page

| Page | What it does (real API, real rows) |
|---|---|
| Sign up / log in / reset | Supabase email + Google (AUTH_MODE=supabase); dev mode skips login |
| Onboarding | create an org (default hours, a service, a resource), pick a template, test call |
| Agents + builder | 4 templates; prompt, greeting, flow states with per-state tools, voice/brain, after-call actions; publish versions, rollback; browser test call |
| Knowledge | documents chunked and indexed; search preview (the same search the agent's tool uses) |
| Phone numbers | free browser test lines; Twilio numbers only when Twilio is configured |
| Live calls | live list + server-sent events; the outbound "pretend phone" rings here (answer / decline) |
| Calls + call detail | transcript, every tool call with input and output, latency waterfall per turn, messages |
| Scheduled calls, campaigns | one-off and recurring calls, campaigns spread over a window in each contact's time zone, retries, attempts with "blocked: DNC" reasons |
| Bookings, calendar | business and calling hours, services, resources, holidays, availability preview; cancel / move |
| Contacts | CRM with E.164 phones, CSV import, consent, do-not-call |
| Analytics | only computed from real rows (empty org = zeros) |
| Evaluations | run the 150-scenario suite from the dashboard, results by family, transcripts |
| Integrations, settings | provider status (paid ones off without keys), team + roles, API keys (shown once), signed webhooks + deliveries |

## Where things are

```
backend/app/
  core/ db/ auth/        settings, errors, phones; tables + sessions (RLS); Supabase/dev/API-key auth
  api/                   deps (who is asking, which org), routers (/v1/...), ws.py (browser call)
  services/ repositories/ schemas/   the dashboard API's logic, queries and typed shapes
  agents/ kb/            agent templates; knowledge chunk + embed + search
  voice/                 orchestrator, brains (rules | openrouter), nlu, speech ports, audio/VAD, session, recorder, live
  tools/ calendar/       the checked tool layer; calendar port (builtin | google | calcom) and booking service
  scheduler/ telephony/  compliance guard, tick, rules, campaigns; dialers (browser | twilio) and Twilio routes
  messaging/ webhooks/ postcall/   SMS/email adapters (log by default), signed webhooks, after-call actions
  evals/                 runs eval/ from the API
backend/eval/            150 SIMULATED scenarios, pretend caller, harness, scoring, CLI
backend/migrations/      0001 schema, 0002 booking rules + RLS
frontend/src/            api/ (typed client), lib/ (auth, org, audio, call session), components/, pages/
design/mockups/          the approved mock-ups the UI reproduces
```

Frontend notes: ESLint runs from its own small package in `frontend/tools/lint` (it pins TypeScript 5.9 for
typescript-eslint, while the app builds with TypeScript 7); the microphone AudioWorklet is a plain file in
`frontend/public/audio/` (worklets load by URL); the paper texture's SVG filter is hidden in `index.html`.

## Paid switches (all off by default)

`LLM_PROVIDER=openrouter`, `STT_PROVIDER/TTS_PROVIDER=speech` (Modal GPU) or `deepgram`/`elevenlabs`,
`TELEPHONY_PROVIDER=twilio`, `SMS_PROVIDER=twilio`, `EMAIL_PROVIDER=resend`. Each adapter is unit-tested with mocked
HTTP only; none has been run against the real service.

## Known gaps

- The rule brain reads "What should I bring to my appointment?" as a booking request (4 holdout failures).
- Knowledge search is lexical (hashed bag of words + Postgres full text): it misses paraphrases.
- The live monitor's event hub is in memory, so the web app runs as one container (`max_containers=1`).
- The WebSocket ticket key is derived from `DATABASE_URL` + the Supabase JWT secret; a dedicated `SESSION_SECRET`
  would be cleaner.
- LLM replies are not streamed sentence by sentence (the grounding check runs on the whole reply first).
