# Relay architecture

Read this with `docs/CONTRACTS.md` (every API shape) and `backend/app/db/models.py` (every table).

## 1. The layers

```
 HTTP / WebSocket ──► api/ (routers: parse + validate, nothing else)
                        │   deps.py: who is asking (auth port) → which org → an org-scoped DB session
                        ▼
                      services/ + tools/ + scheduler/ ...   (the rules of the business)
                        │
                        ▼
                      repositories/ + SQLAlchemy models ──► Postgres (constraints + RLS have the last word)

 providers behind ports (one Protocol each, adapters chosen by a setting; a typo stops startup):
   auth      app/auth/port.py        dev | supabase (JWKS or HS256) | API key
   brain     app/voice/brains/base.py   rules (offline, default) | openrouter
   STT/TTS   app/voice/speech/ports.py  fake (default) | speech (earshot-speech GPU) | deepgram | elevenlabs
   calendar  app/calendar/port.py    builtin (default) | google | calcom
   messages  app/messaging/port.py   log (default: "logged, not sent") | twilio_sms | resend_email
   dialler   app/telephony/dialer.py browser "pretend phone" (default) | twilio
```

## 2. One inbound turn

```
 browser mic ─PCM16 16 kHz─► api/ws.py ─► voice/session.py CallSession
                                           │ audio/endpoint.py: Silero VAD + smart turn → "caller stopped"
                                           │ speech STT → text                         (stt_ms)
                                           ▼
                                 voice/orchestrator.py Conversation.user(text)
                                           │ brain proposes: reply text + tool calls    (llm_ms)
                                           │ orchestrator checks the tool is allowed in this state
                                           ▼
                                 tools/executor.py DbToolExecutor.run(ctx, call)       (tool_ms)
                                           │ validate args · code makes ids + idempotency key
                                           │ run → Postgres checks → one tool_runs row
                                           ▼
                                 grounding.py: every time said must come from a tool result
                                           │ sentences.py → speech TTS → PCM16 24 kHz   (tts_ms)
                                           ▼
 browser speaker ◄──────────────── audio; barge-in stops it and cuts history to what was heard
 recorder.py writes calls + turns (with each stage's ms) and pushes live events (voice/live.py → SSE)
 call end → postcall/service.py: summary, confirmation, CRM note, webhook, follow-up if the goal was missed
```

The state machine (`schemas/agent_spec.py` Flow, enforced in `voice/orchestrator.py`):

```
 greet ─► identify ─► collect ─► confirm ─► act ─► close
   any state ─► transfer (asked for a human, too many failed tries, a tool is down) · off_topic (knowledge base)
 tools allowed = the state's own tools + flow.any_tools (transfer, take_message, knowledge, callback, end_call)
```

## 3. Why bookings are safe

```
 book_slot ─► INSERT bookings (idempotency_key = sha256(call, tool, slot, contact))
               ├ no_overlap  EXCLUDE USING gist (resource_id =, tstzrange &&)  → IntegrityError → "slot_taken"
               └ one_per_key UNIQUE (org_id, idempotency_key)                   → return the first booking
```

Free slots are computed (business hours − bookings, `calendar/availability.py`), never stored, so there is no
second copy of the truth. A slot id is an encoded (resource, start, service) that is checked again at booking.

## 4. Tenancy

`db/session.py`: `org_session(org_id)` runs `SET LOCAL ROLE relay_app` (no BYPASSRLS) and sets
`app.current_org`; migration 0002 puts an `org_isolation` policy on every table. Repositories also filter by
org_id, so a bug has to beat two checks. `system_session()` is for server code that spans orgs (scheduler,
sign-up, call pipeline), and it takes org_id from the agent or number, never from the caller.

## 5. Outbound

```
 Modal cron (modal_app.py scheduler_tick, every minute) ─► scheduler/worker.py run_tick
   expand call_rules (RRULE, dedupe key) → claim due scheduled_calls FOR UPDATE SKIP LOCKED
   → compliance.py check_outbound: consent? DNC? calling hours + days in the CONTACT's zone? holiday?
       no  → attempt "blocked: <reasons>"        yes → call_attempts row (unique attempt_no) → dialler
   browser dialler: the attempt "rings" on the Live page until answered, declined (busy) or expired (no answer)
   → scheduler/outcomes.py: done · retry with backoff · follow-up · failed after max attempts
```

## 6. Evals

`backend/eval/`: each scenario builds a scratch org, talks to the real `Conversation` + `DbToolExecutor` with a
scripted caller at a fixed clock, scores the database at the end, then deletes the org. Scheduler families call
`run_tick(org_id=...)`, so they never touch another org. See EVAL.md.

## 7. Deploy

`modal_app.py`: `web` (FastAPI ASGI + built UI, CPU, one container), `scheduler_tick` (cron), `migrate`
(alembic). Speech is the already-deployed `earshot-speech` GPU app over HTTPS. Secrets come from the Modal secret
`relay-app`. See DEPLOY.md.
