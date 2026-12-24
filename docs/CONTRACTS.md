# Relay contracts (the shapes every part agrees on)

Source of truth, in this order: `backend/app/db/models.py` (tables), `backend/app/schemas/agent_spec.py`
(what an agent is), `backend/app/tools/contract.py` (how a tool is called), then this file (HTTP API and the
module seams). The frontend's `src/api/types.ts` mirrors the JSON shapes below field for field.

## Conventions

- JSON, snake_case keys. Ids are UUID strings. Times are ISO 8601 with offset, stored and sent in UTC
  (`2026-12-24T15:30:00Z`); the UI converts to the org / contact time zone. Dates are `YYYY-MM-DD`.
- Phones are E.164 (`+15550142277`). The API accepts loose input (`555 014 2277` with a default region) and
  normalises it; a number that is not a full valid number is refused with `invalid_phone`.
- Lists: `GET ...?limit=50&offset=0` → `{"items": [...], "total": 123}`.
- Errors: HTTP 4xx/5xx with `{"error": {"code": "slot_taken", "message": "That time was just booked."}}`.
  Codes: `unauthorized` 401, `forbidden` 403, `not_found` 404, `conflict` 409, `invalid` 422 (validation, with
  `"fields": {...}`), `invalid_phone` 422, `slot_taken` 409, `blocked` 409, `paid_provider_off` 409.
- Auth: `Authorization: Bearer <Supabase JWT>` (AUTH_MODE=supabase) or nothing (AUTH_MODE=dev: the dev user).
  `X-Org-Id: <uuid>` picks the org; without it, the user's first org. Roles: owner > admin > member > viewer.
  Viewer may only GET. Admin+ for numbers, integrations, webhooks, api keys, team. Owner for deleting the org.
- Public API keys: `Authorization: Bearer rk_live_...` works on every `/v1` route as role `admin` of its org.

## FastAPI dependencies (backend/app/api/deps.py, owned by backend core)

```python
@dataclass(frozen=True)
class RequestContext:          # who is asking, for which org
    user_id: uuid.UUID | None  # None for API-key calls
    email: str
    org_id: uuid.UUID
    role: Literal["owner", "admin", "member", "viewer"]

CurrentUser  = Annotated[AuthUser, Depends(current_user)]        # logged in, maybe no org yet
Ctx          = Annotated[RequestContext, Depends(request_context)]
Db           = Annotated[AsyncSession, Depends(org_db)]          # org_session(ctx.org_id): RLS applies
def require_role(min_role) -> Depends                              # e.g. dependencies=[require_role("admin")]
```

Errors: raise `app.core.errors.AppError(code, message, status=...)`; a handler turns it into the body above.

## HTTP API

Owner of each router in brackets: [core] backend core, [act] actions/scheduler, [voice] voice, [eval] evals.

### Config, me, orgs [core]
- `GET /api/health` → `{"ok": true, "db": true, "providers": {"llm": "rules", "stt": "fake", "tts": "fake", "telephony": "browser", "calendar": "builtin", "sms": "log", "email": "log"}}`
- `GET /api/config` (no auth) → `{"auth_mode": "dev"|"supabase", "supabase_url": str, "supabase_publishable_key": str, "environment": str}`
- `GET /v1/me` → `{"user": {"id","email","name"}, "memberships": [{"org": Org, "role"}]}` (accepts pending invites on first call)
- `POST /v1/orgs` `{"name", "time_zone"}` → `Org` (caller becomes owner; creates default calendar_settings, one "General" service of 30 min and one resource "Front desk")
- `GET /v1/orgs/current` → `Org`; `PATCH /v1/orgs/current` `{"name"?, "time_zone"?}` (admin)
- `GET /v1/team` → `{"members": [{"user_id","email","name","role","created_at"}], "invites": [{"id","email","role","created_at"}]}`
- `POST /v1/team/invites` `{"email","role"}` (admin); `DELETE /v1/team/invites/{id}`; `PATCH /v1/team/members/{user_id}` `{"role"}` (owner); `DELETE /v1/team/members/{user_id}` (admin)

`Org = {"id","name","slug","time_zone","created_at"}`

### Agents [core]
- `GET /v1/agents` → list of `AgentSummary = {"id","name","template","status","published_version","draft_changed": bool, "number": str|null, "calls_7d": int, "booked_7d": int, "updated_at"}`
- `GET /v1/agents/templates` → `[{"template","name","description","spec": AgentSpec}]` (booking, reminder, support, custom)
- `POST /v1/agents` `{"name","template"}` (spec from the template) or `{"name","template","spec"}` → `Agent`
- `GET /v1/agents/{id}` → `Agent = {"id","name","template","status","published_version","draft": AgentSpec, "draft_changed": bool, "created_at","updated_at"}`
- `PATCH /v1/agents/{id}` `{"name"?, "status"?: "live"|"paused", "draft"?: AgentSpec}` → `Agent`
- `DELETE /v1/agents/{id}` (admin)
- `POST /v1/agents/{id}/publish` `{"note"?}` → `AgentVersion = {"id","version","note","created_at","published_by"}`; status becomes live
- `GET /v1/agents/{id}/versions` → `[AgentVersion]`; `GET /v1/agents/{id}/versions/{version}` → `AgentVersion & {"spec"}`
- `POST /v1/agents/{id}/rollback/{version}` → `Agent` (draft = that version's spec)
- `GET /v1/tools` → `[{"name","description","checked_by": str, "args": JSONSchema}]` (all tools, for the builder) [act]

### Knowledge [core]
- `GET /v1/kb?agent_id=` → `{"items": [KbDocument]}`; `KbDocument = {"id","agent_id","title","source","status","chunk_count","created_at","updated_at"}`
- `POST /v1/kb` `{"title","content","agent_id"?, "source"?}` → `KbDocument` (indexed synchronously: chunk + embed)
- `GET /v1/kb/{id}` → `KbDocument & {"content"}`; `PATCH /v1/kb/{id}` `{"title"?,"content"?}` (re-indexes); `DELETE /v1/kb/{id}`
- `POST /v1/kb/{id}/reindex` → `KbDocument`
- `POST /v1/kb/search` `{"query","agent_id"?, "k"?: 4}` → `{"hits": [{"chunk_id","document_id","title","text","score"}]}` (same search the tool uses)

### Phone numbers [core]
- `GET /v1/numbers` → `{"items": [PhoneNumber]}`; `PhoneNumber = {"id","e164","label","provider","agent_id","agent_name","status","created_at"}`
- `POST /v1/numbers` `{"provider": "browser", "label", "agent_id"?}` → a free browser test line (e164 `+1555` + 7 digits, unique). `provider: "twilio"` → 409 `paid_provider_off` unless TELEPHONY_PROVIDER=twilio and keys set, then `{"e164"}` of an already-owned Twilio number is attached (we never buy numbers from the API).
- `PATCH /v1/numbers/{id}` `{"label"?, "agent_id"?, "status"?}`; `DELETE /v1/numbers/{id}` (admin)

### Contacts and do-not-call [core]
- `GET /v1/contacts?q=&tag=&limit&offset` → `{"items": [Contact], "total"}`; `Contact = {"id","name","phone_e164","email","time_zone","consent_outbound","tags","notes","dnc": bool,"last_called_at","created_at","updated_at"}`
- `POST /v1/contacts` `{"name","phone","email"?,"time_zone"?,"consent_outbound"?,"tags"?,"notes"?}`; `GET/PATCH/DELETE /v1/contacts/{id}`
- `POST /v1/contacts/import` `{"csv": "name,phone,email,time_zone,consent\n..."}` → `{"created","updated","skipped": [{"row","reason"}]}`
- `GET /v1/contacts/{id}/activity` → `{"calls": [CallSummary], "bookings": [Booking], "messages": [Message]}`
- `GET /v1/dnc` → `{"items": [{"id","phone_e164","reason","created_at"}]}`; `POST /v1/dnc` `{"phone","reason"?}`; `DELETE /v1/dnc/{id}`

### Calendar and bookings [core; availability math in act]
- `GET /v1/calendar/settings` → `CalendarSettings = {"time_zone","business_hours","calling_hours","slot_minutes","buffer_minutes","horizon_days","min_notice_minutes","holidays", "provider": "builtin"|"google"|"calcom"}`; `PUT` same body (admin)
- `GET/POST /v1/services`, `PATCH/DELETE /v1/services/{id}`; `Service = {"id","name","duration_minutes","buffer_minutes","active"}`
- `GET/POST /v1/resources`, `PATCH/DELETE /v1/resources/{id}`; `Resource = {"id","name","kind","service_ids","working_hours","active"}`
- `GET /v1/calendar/availability?service_id=&date=YYYY-MM-DD&days=1&part_of_day=morning|afternoon|evening` → `{"slots": [Slot]}`; `Slot = {"slot_id","resource_id","resource_name","service_id","starts_at","ends_at"}` (`slot_id` is an opaque token encoding resource + start + service, checked again at booking)
- `GET /v1/bookings?from=&to=&status=&resource_id=&contact_id=` → `{"items": [Booking], "total"}`; `Booking = {"id","contact_id","contact_name","contact_phone","resource_id","resource_name","service_id","service_name","call_id","starts_at","ends_at","status","sync_status","notes","created_at"}`
- `POST /v1/bookings` `{"slot_id","contact_id","notes"?}` → `Booking` (409 `slot_taken` from the exclusion constraint)
- `PATCH /v1/bookings/{id}` `{"status": "cancelled"}` or `{"slot_id": new}` (reschedule in one transaction) or `{"notes"}` → `Booking`

### Calls and traces [core reads; voice writes]
- `GET /v1/calls?direction=&outcome=&agent_id=&q=&from=&to=&limit&offset` → `{"items": [CallSummary], "total"}`;
  `CallSummary = {"id","number","agent_id","agent_name","agent_version","direction","channel","from_number","to_number","contact_id","contact_name","status","state","outcome","summary","is_test","started_at","ended_at","duration_ms","turn_count","tool_count","p95_first_audio_ms"}`
- `GET /v1/calls/{id}` → `CallDetail = CallSummary & {"turns": [Turn], "tool_runs": [ToolRun], "messages": [Message], "booking_ids": [id]}`;
  `Turn = {"idx","speaker","text","heard_text","state","at_ms","vad_ms","stt_ms","llm_ms","tool_ms","tts_ms","first_audio_ms","interrupted"}`;
  `ToolRun = {"id","turn_idx","tool","state","input","output","ok","error","ms","idempotency_key","created_at"}`;
  `Message = {"id","channel","to","body","status","provider","created_at"}`
- `GET /v1/messages?limit&offset` → `{"items": [Message], "total"}`

### Voice: test calls, ringing, live monitor [voice]
- `POST /v1/agents/{id}/test-call` `{"use_draft": true}` → `{"call_id", "ws_url": "/ws/call/<token>", "expires_in": 120}`
- `WS /ws/call/{token}` browser call. Client → server: binary frames = 16-bit mono PCM 16 kHz (20 ms frames), or text
  JSON `{"type": "text", "text": "..."}` (typed turn, for tests and accessibility), `{"type": "hangup"}`.
  Server → client: binary frames = 16-bit mono PCM 24 kHz (agent speech), text JSON events:
  `{"type":"ready","call_id","sample_rate_in":16000,"sample_rate_out":24000}`,
  `{"type":"vad","speaking":bool}`, `{"type":"partial","text"}`, `{"type":"turn","speaker","text","state","idx"}`,
  `{"type":"agent_text","text","final":bool}`, `{"type":"tool","tool","ok","ms","input","output"}`,
  `{"type":"state","state"}`, `{"type":"barge_in","heard_text"}`, `{"type":"latency","idx","vad_ms","stt_ms","llm_ms","tool_ms","tts_ms","first_audio_ms"}`,
  `{"type":"ended","outcome","summary"}`, `{"type":"error","code","message"}`
- `GET /v1/calls/ringing` → `{"items": [{"attempt_id","scheduled_call_id","contact_name","to_number","agent_name","purpose","ring_expires_at"}]}` (browser "pretend phone" for outbound calls)
- `POST /v1/calls/ringing/{attempt_id}/answer` → `{"call_id","ws_url","expires_in"}`; `POST /v1/calls/ringing/{attempt_id}/decline` → 204 (counts as busy)
- `GET /v1/live` → `{"items": [LiveCall]}`; `LiveCall = CallSummary & {"last_lines": [{"speaker","text","at_ms"}], "last_first_audio_ms"}`
- `GET /v1/live/stream` (SSE) → events `call_started` (LiveCall), `line` (`{"call_id","speaker","text","state","at_ms"}`), `state` (`{"call_id","state"}`), `tool` (`{"call_id","tool","ok"}`), `call_ended` (`{"call_id","outcome"}`). SSE cannot send headers: the token goes as `?access_token=` and the org as `?org_id=`.
- `POST /telephony/twilio/voice` (Twilio webhook, signature checked) → TwiML `<Connect><Stream url="wss://.../telephony/twilio/stream"/>`; `WS /telephony/twilio/stream` (Media Streams, mu-law 8 kHz); `POST /telephony/twilio/status` (call status callback for outbound attempts). All three answer 503 unless TELEPHONY_PROVIDER=twilio.

### Outbound: scheduled calls, rules, campaigns [act]
- `GET /v1/scheduled-calls?status=&source=&from=&to=&limit&offset` → `{"items": [ScheduledCall], "total"}`;
  `ScheduledCall = {"id","agent_id","agent_name","contact_id","contact_name","contact_phone","contact_time_zone","due_at","source","source_id","purpose","status","attempts","max_attempts","last_reason","created_at"}`
- `POST /v1/scheduled-calls` `{"agent_id","contact_id","due_at","purpose"?,"max_attempts"?}` → `ScheduledCall` (refused with `blocked` if outside calling hours in the contact's zone, unless `"next_allowed": true` moves it to the next allowed time)
- `PATCH /v1/scheduled-calls/{id}` `{"due_at"?, "status"?: "cancelled"}`; `DELETE` = cancel
- `GET /v1/scheduled-calls/{id}/attempts` → `[CallAttempt]`; `CallAttempt = {"id","attempt_no","result","reason","call_id","started_at","ended_at"}`
- `POST /v1/calls/outbound` `{"agent_id","contact_id","purpose"?}` → `ScheduledCall` due now (compliance guard runs at dial time, so a DNC contact ends `blocked`)
- `GET /v1/call-rules` → `[CallRule]`; `CallRule = {"id","agent_id","agent_name","name","rrule","time_zone","purpose","audience","active","next_run_at","last_run_at","created_at"}`; `POST`, `PATCH /v1/call-rules/{id}`, `DELETE`; `GET /v1/call-rules/preview?rrule=&time_zone=&count=5` → `{"next": [iso,...]}`
- `GET /v1/campaigns` → `[CampaignSummary]`; `CampaignSummary = Campaign & {"counts": {"contacts","pending","scheduled","done","failed","blocked"}, "answer_rate": float|null}`;
  `Campaign = {"id","name","agent_id","agent_name","purpose","status","window","max_attempts","backoff_minutes","starts_on","ends_on","created_at","updated_at"}`
- `POST /v1/campaigns` `{"name","agent_id","purpose","window","max_attempts","backoff_minutes","starts_on"?,"ends_on"?,"contact_ids"?: [...], "tag"?: str}`; `GET/PATCH/DELETE /v1/campaigns/{id}`
- `POST /v1/campaigns/{id}/contacts` `{"contact_ids"?, "tag"?}` → `{"added"}`; `POST /v1/campaigns/{id}/start` (creates one scheduled call per contact, spread over the window), `POST /v1/campaigns/{id}/pause`
- `GET /v1/campaigns/{id}/attempts?limit&offset` → `{"items": [CallAttempt & {"contact_name","contact_phone","scheduled_call_id"}], "total"}`
- `GET /v1/compliance/check?contact_id=&at=` → `{"allowed": bool, "reasons": ["dnc"|"no_consent"|"outside_calling_hours"|"holiday"], "next_allowed_at": iso|null}`
- `POST /v1/scheduler/tick` (admin; runs one scheduler tick now; the UI's "Run now" for local use) → `TickReport = {"expanded_rules","claimed","dialled","blocked","expired_rings","retried","webhooks_sent"}`

### Integrations, webhooks, API keys [core; adapters in act/voice]
- `GET /v1/integrations` → `[{"kind","name","category": "calendar"|"crm"|"telephony"|"speech"|"llm"|"messaging"|"webhook","enabled","status","configured": bool (keys present in env),"paid": bool,"config","last_error","description"}]` (every kind listed, row or not)
- `PUT /v1/integrations/{kind}` `{"enabled","config"}` (admin) → refused `paid_provider_off` when the env keys are missing
- `POST /v1/integrations/{kind}/test` → `{"ok", "message"}` (no paid call: checks config only, or pings free endpoints)
- `GET /v1/webhooks` → `[{"id","url","events","active","created_at","signing_secret_preview"}]`; `POST /v1/webhooks` `{"url","events"}` → includes full `"signing_secret"` once; `PATCH/DELETE /v1/webhooks/{id}`; `GET /v1/webhooks/{id}/deliveries` → `[{"id","event","status","attempts","last_status_code","created_at"}]`; `POST /v1/webhooks/{id}/test` → sends a `ping` event
- Webhook events: `call.started`, `call.ended`, `booking.created`, `booking.cancelled`, `booking.rescheduled`, `callback.scheduled`, `transfer.requested`, `message.taken`, `ping`. Body `{"id","event","created_at","org_id","data"}`; header `X-Relay-Signature: t=<unix>,v1=<hex hmac_sha256(secret, f"{t}.{body}")>`
- `GET /v1/api-keys` → `[{"id","name","prefix","created_at","last_used_at","revoked_at"}]`; `POST /v1/api-keys` `{"name"}` → `& {"key"}` once; `DELETE /v1/api-keys/{id}` (revoke)

### Analytics [core]
- `GET /v1/analytics?from=&to=&agent_id=` → `{"totals": {"calls","inbound","outbound","answered_rate","booked","transferred","callbacks","booking_rate","avg_duration_ms","p50_first_audio_ms","p95_first_audio_ms","tool_success_rate","interruptions"}, "daily": [{"date","calls","booked","transferred"}], "outcomes": [{"outcome","count"}], "latency": {"stt","llm","tool","tts","vad"} (p50 ms each), "tools": [{"tool","runs","ok_rate","p50_ms"}], "hours": [{"hour","calls"}]}`. Only real rows; empty org → zeros and empty lists.

### Evaluations [eval]
- `GET /v1/evals/scenarios` → `{"families": [{"family","count","description"}], "total"}`
- `POST /v1/evals/run` `{"families"?: [...], "brain"?: "rules"}` → `EvalRun` (runs in the background on a scratch org; `brain: "openrouter"` → 409 `paid_provider_off` unless allowed)
- `GET /v1/evals` → `[EvalRun]`; `EvalRun = {"id","status","brain","scenario_count","passed_count","metrics","started_at","finished_at"}`;
  `metrics = {"task_completion","booking_accuracy","tool_call_accuracy","transfer_accuracy","compliance_blocks","callback_accuracy","interruption_recovery","double_bookings": int,"by_family": {family: {"passed","total"}}}` (rates 0..1)
- `GET /v1/evals/{run_id}` → `EvalRun & {"results": [{"scenario_id","family","passed","failure_reason","metrics"}]}`; `GET /v1/evals/{run_id}/results/{scenario_id}` → `& {"transcript": [EvalLine]}`;
  `EvalLine = {"speaker": "agent"|"caller"|"tool"|"barge_in", "text", "state"?, "tool"?, "caller"?}` (written by `eval/harness.py`)

## Module seams (Python)

| Seam | Lives in | Owner | Used by |
|---|---|---|---|
| `ToolExecutor` (`app/tools/contract.py`), real one `app/tools/executor.py: DbToolExecutor()` | tools | act | voice orchestrator, evals |
| `CalendarPort` `app/calendar/port.py` + `builtin.py`, `google.py`, `calcom.py` | calendar | act | tools, bookings API |
| `availability(session, org_id, service_id, start, end, part_of_day)` and `book(...)` in `app/calendar/service.py` | calendar | act | tools, `/v1/calendar/availability`, `/v1/bookings` |
| `MessagingPort` `app/messaging/` (log, twilio_sms, resend) | messaging | act | tools, post-call |
| `send_event(org_id, event, data)` `app/webhooks/sender.py` | webhooks | act | tools, post-call, voice |
| `Dialer` `app/telephony/dialer.py` (`BrowserDialer` in act; `TwilioDialer` in voice `app/telephony/twilio.py`) | telephony | act + voice | scheduler |
| `run_tick(now) -> TickReport` `app/scheduler/worker.py`; `python -m app.scheduler.worker [--loop]` | scheduler | act | Modal cron, `/v1/scheduler/tick` |
| `check_outbound(session, org_id, contact, at) -> Verdict` `app/scheduler/compliance.py` | scheduler | act | scheduler, tools (schedule_callback) |
| `record_outbound_result(attempt_id, call_id, outcome)` `app/scheduler/outcomes.py` | scheduler | act | voice (when an outbound call ends) |
| `run_post_call(org_id, call_id)` `app/postcall/service.py` | postcall | act | voice (call end) |
| `Conversation` `app/voice/orchestrator.py`: `await conv.start() -> Reply`, `await conv.user(text) -> Reply`, `conv.barge_in(heard_text)`; `Reply = {text, state, tool_results, ended, outcome}` | voice | voice | WS session, Twilio, evals |
| `Brain` port `app/voice/brains/` (`RuleBrain` default, `OpenRouterBrain`) | voice | voice | orchestrator |
| `CallRecorder` `app/voice/recorder.py` (calls, turns rows; publishes live events) | voice | voice | sessions, evals |
| `search(session, org_id, query, agent_id, k)` `app/kb/search.py`; `index_document(...)` `app/kb/index.py` | kb | core | tools (search_knowledge), `/v1/kb` |
| `normalize_phone(raw, region) -> str` (raises `InvalidPhone`) `app/core/phones.py` | core | core | everyone |
| `AuthPort` `app/auth/port.py`: `verify(token) -> AuthUser | None`; adapters `supabase.py` (JWKS ES256/RS256, or HS256 secret), `dev.py` | auth | core | deps, WS/SSE |
