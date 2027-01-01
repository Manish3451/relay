// The JSON shapes of the Relay API, field for field as in docs/CONTRACTS.md (and backend/app/schemas/agent_spec.py).
// Ids are UUID strings; times are ISO 8601 strings in UTC; dates are "YYYY-MM-DD".

export type Id = string;
export type Iso = string;
export type Page<T> = { items: T[]; total: number };
export type Items<T> = { items: T[] };

export type Role = "owner" | "admin" | "member" | "viewer";

// ---------------------------------------------------------------- config, me, orgs, team
export type AppConfig = {
  auth_mode: "dev" | "supabase";
  supabase_url: string;
  supabase_publishable_key: string;
  environment: string;
};

export type Health = {
  ok: boolean;
  db: boolean;
  providers: Record<"llm" | "stt" | "tts" | "telephony" | "calendar" | "sms" | "email", string>;
};

export type SpeechStatus = { provider: string; ready: boolean; sleeps: boolean; detail: string | null };

export type Org = { id: Id; name: string; slug: string; time_zone: string; created_at: Iso };
export type Me = {
  user: { id: Id; email: string; name: string };
  memberships: { org: Org; role: Role }[];
};
export type TeamMember = { user_id: Id; email: string; name: string; role: Role; created_at: Iso };
export type Invite = { id: Id; email: string; role: Role; created_at: Iso };
export type Team = { members: TeamMember[]; invites: Invite[] };

// ---------------------------------------------------------------- agents
export const TOOL_NAMES = [
  "find_contact", "create_contact", "update_contact",
  "check_availability", "book_slot", "reschedule_booking", "cancel_booking", "find_bookings",
  "send_confirmation", "send_webhook",
  "transfer_to_human", "take_message", "schedule_callback", "search_knowledge", "end_call",
] as const;
export type ToolName = (typeof TOOL_NAMES)[number];

export const STATE_NAMES = ["greet", "identify", "collect", "confirm", "act", "close", "transfer", "off_topic"] as const;
export type StateName = (typeof STATE_NAMES)[number];

export const OUTCOMES = [
  "booked", "rescheduled", "cancelled", "transferred", "callback_scheduled", "message_taken",
  "info_given", "no_action", "wrong_number", "voicemail", "failed",
] as const;
export type Outcome = (typeof OUTCOMES)[number];

export type FlowState = { name: StateName; instruction: string; tools: ToolName[] };
export type Flow = { states: FlowState[]; any_tools: ToolName[] };
export type VoiceSettings = {
  stt: "speech" | "deepgram" | "fake";
  tts: "speech" | "elevenlabs" | "fake";
  voice: string;
  speed: number;
  language: "en" | "hi";
  endpointing: "smart" | "fixed";
  fixed_silence_ms: number;
};
export type BrainSettings = { provider: "rules" | "openrouter"; model: string; temperature: number };
export type AfterCall = {
  send_confirmation: boolean;
  confirmation_channel: "sms" | "email";
  update_crm: boolean;
  webhook: boolean;
  follow_up_if_missed: boolean;
  follow_up_delay_hours: number;
};
// what the after-call step pulls out of the transcript as JSON (backend/app/schemas/agent_spec.py Extraction)
export type FieldType = "text" | "number" | "date" | "phone" | "yes_no" | "list";
export type ItemField = { name: string; type: "text" | "number"; description: string };
export type ExtractField = { name: string; type: FieldType; description: string; item_fields: ItemField[] };
export type Extraction = { enabled: boolean; fields: ExtractField[] };
export type AgentSpec = {
  prompt: string;
  greeting: string;
  persona_name: string;
  business_name: string;
  default_service: string | null;
  transfer_number: string | null;
  max_failed_tries: number;
  outcomes: Outcome[];
  flow: Flow;
  voice: VoiceSettings;
  brain: BrainSettings;
  after_call: AfterCall;
  extraction: Extraction;
};

export type AgentTemplate = "booking" | "reminder" | "support" | "order" | "custom";
export type AgentStatus = "draft" | "live" | "paused";

export type AgentSummary = {
  id: Id;
  name: string;
  template: AgentTemplate;
  status: AgentStatus;
  published_version: number | null;
  draft_changed: boolean;
  number: string | null;
  calls_7d: number;
  booked_7d: number;
  updated_at: Iso;
};
export type Agent = {
  id: Id;
  name: string;
  template: AgentTemplate;
  status: AgentStatus;
  published_version: number | null;
  draft: AgentSpec;
  draft_changed: boolean;
  created_at: Iso;
  updated_at: Iso;
};
export type TemplateInfo = { template: AgentTemplate; name: string; description: string; spec: AgentSpec };
export type AgentVersion = { id: Id; version: number; note: string; created_at: Iso; published_by: Id | null };
export type AgentVersionDetail = AgentVersion & { spec: AgentSpec };
export type ToolInfo = { name: ToolName; description: string; checked_by: string; args: Record<string, unknown> };

// ---------------------------------------------------------------- knowledge
export type KbStatus = "pending" | "indexed" | "failed";
export type KbDocument = {
  id: Id;
  agent_id: Id | null;
  title: string;
  source: string;
  status: KbStatus;
  chunk_count: number;
  created_at: Iso;
  updated_at: Iso;
};
export type KbDocumentDetail = KbDocument & { content: string };
export type KbHit = { chunk_id: Id; document_id: Id; title: string; text: string; score: number };

// ---------------------------------------------------------------- numbers, contacts, dnc
export type PhoneNumber = {
  id: Id;
  e164: string;
  label: string;
  provider: "browser" | "twilio";
  agent_id: Id | null;
  agent_name: string | null;
  status: "active" | "released";
  created_at: Iso;
};
export type Contact = {
  id: Id;
  name: string;
  phone_e164: string;
  email: string | null;
  time_zone: string | null;
  consent_outbound: boolean;
  tags: string[];
  notes: string;
  dnc: boolean;
  last_called_at: Iso | null;
  created_at: Iso;
  updated_at: Iso;
};
export type ContactInput = {
  name: string;
  phone: string;
  email?: string | null;
  time_zone?: string | null;
  consent_outbound?: boolean;
  tags?: string[];
  notes?: string;
};
export type ImportResult = { created: number; updated: number; skipped: { row: number; reason: string }[] };
export type DncEntry = { id: Id; phone_e164: string; reason: string; created_at: Iso };

// ---------------------------------------------------------------- calendar and bookings
export type Weekday = "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun";
export const WEEKDAYS: Weekday[] = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
export type BusinessHours = Record<Weekday, [string, string][]>;
export type CallingHours = { start: string; end: string; days: Weekday[] };
export type CalendarSettings = {
  time_zone: string;
  business_hours: BusinessHours;
  calling_hours: CallingHours;
  slot_minutes: number;
  buffer_minutes: number;
  horizon_days: number;
  min_notice_minutes: number;
  holidays: string[];
  provider: "builtin" | "google" | "calcom";
};
export type Service = { id: Id; name: string; duration_minutes: number; buffer_minutes: number | null; active: boolean };
export type Resource = {
  id: Id;
  name: string;
  kind: string;
  service_ids: Id[];
  working_hours: BusinessHours | null;
  active: boolean;
};
export type Slot = {
  slot_id: string;
  resource_id: Id;
  resource_name: string;
  service_id: Id;
  starts_at: Iso;
  ends_at: Iso;
};
export type BookingStatus = "confirmed" | "cancelled";
export type SyncStatus = "local" | "pushed" | "pending_push" | "failed";
export type Booking = {
  id: Id;
  contact_id: Id;
  contact_name: string;
  contact_phone: string;
  resource_id: Id;
  resource_name: string;
  service_id: Id;
  service_name: string;
  call_id: Id | null;
  starts_at: Iso;
  ends_at: Iso;
  status: BookingStatus;
  sync_status: SyncStatus;
  notes: string;
  created_at: Iso;
};

// ---------------------------------------------------------------- calls and traces
export type Direction = "inbound" | "outbound";
export type Channel = "browser" | "twilio" | "simulated";
export type CallStatus = "ringing" | "live" | "ended" | "failed";
export type CallSummary = {
  id: Id;
  number: number;
  agent_id: Id | null;
  agent_name: string | null;
  agent_version: number | null; // null = a test call on the draft
  direction: Direction;
  channel: Channel;
  from_number: string;
  to_number: string;
  contact_id: Id | null;
  contact_name: string | null;
  status: CallStatus;
  state: string;
  outcome: Outcome | null;
  summary: string;
  is_test: boolean;
  started_at: Iso;
  ended_at: Iso | null;
  duration_ms: number | null;
  turn_count: number;
  tool_count: number;
  p95_first_audio_ms: number | null;
};
export type Turn = {
  idx: number;
  speaker: "agent" | "caller";
  text: string;
  heard_text: string | null;
  state: string;
  at_ms: number;
  vad_ms: number | null;
  stt_ms: number | null;
  llm_ms: number | null;
  tool_ms: number | null;
  tts_ms: number | null;
  first_audio_ms: number | null;
  interrupted: boolean;
};
export type ToolRun = {
  id: Id;
  turn_idx: number | null;
  tool: string;
  state: string;
  input: Record<string, unknown>;
  output: Record<string, unknown>;
  ok: boolean;
  error: string | null;
  ms: number;
  idempotency_key: string | null;
  created_at: Iso;
};
export type Message = {
  id: Id;
  channel: "sms" | "email";
  to: string;
  body: string;
  status: "sent" | "logged_not_sent" | "failed";
  provider: string;
  created_at: Iso;
};
export type CallDetail = CallSummary & {
  turns: Turn[];
  tool_runs: ToolRun[];
  messages: Message[];
  booking_ids: Id[];
  extraction: Record<string, unknown> | null; // the call → JSON (after the call; null until then or without fields)
};
export type ContactActivity = { calls: CallSummary[]; bookings: Booking[]; messages: Message[] };

// ---------------------------------------------------------------- voices (GET /v1/voices)
export type VoiceOption = {
  id: string; // what VoiceSettings.voice stores: "af_heart"
  name: string;
  gender: "female" | "male";
  accent: "US" | "UK" | "India";
  model: "Kokoro" | "Maya 2";
  languages: ("en" | "hi")[];
  sample_url: string;
};

// ---------------------------------------------------------------- voice: test calls, ringing, live
export type CallTicket = { call_id: Id; ws_url: string; expires_in: number };
export type Ringing = {
  attempt_id: Id;
  scheduled_call_id: Id;
  contact_name: string;
  to_number: string;
  agent_name: string;
  purpose: string;
  ring_expires_at: Iso;
};
export type LiveLine = { speaker: "agent" | "caller"; text: string; at_ms: number };
export type LiveCall = CallSummary & { last_lines: LiveLine[]; last_first_audio_ms: number | null };

export type LatencyEvent = {
  type: "latency";
  idx: number;
  vad_ms: number | null;
  stt_ms: number | null;
  llm_ms: number | null;
  tool_ms: number | null;
  tts_ms: number | null;
  first_audio_ms: number | null;
};
export type CallEvent =
  | { type: "ready"; call_id: Id; sample_rate_in: number; sample_rate_out: number }
  | { type: "vad"; speaking: boolean }
  | { type: "partial"; text: string }
  | { type: "turn"; speaker: "agent" | "caller"; text: string; state: string; idx: number }
  | { type: "agent_text"; text: string; final: boolean }
  | { type: "tool"; tool: string; ok: boolean; ms: number; input: Record<string, unknown>; output: Record<string, unknown> }
  | { type: "state"; state: string }
  | { type: "barge_in"; heard_text: string }
  | LatencyEvent
  | { type: "ended"; outcome: Outcome | null; summary: string }
  | { type: "error"; code: string; message: string };

// ---------------------------------------------------------------- outbound
export type ScheduleSource = "one_off" | "rule" | "campaign" | "callback" | "reminder" | "follow_up";
export type ScheduleStatus =
  | "scheduled" | "calling" | "done" | "no_answer" | "busy" | "retrying" | "blocked" | "failed" | "cancelled";
export type ScheduledCall = {
  id: Id;
  agent_id: Id;
  agent_name: string;
  contact_id: Id;
  contact_name: string;
  contact_phone: string;
  contact_time_zone: string | null;
  due_at: Iso;
  source: ScheduleSource;
  source_id: Id | null;
  purpose: string;
  status: ScheduleStatus;
  attempts: number;
  max_attempts: number;
  last_reason: string | null;
  created_at: Iso;
};
export type AttemptResult = "ringing" | "answered" | "no_answer" | "busy" | "blocked" | "failed";
export type CallAttempt = {
  id: Id;
  attempt_no: number;
  result: AttemptResult;
  reason: string | null;
  call_id: Id | null;
  started_at: Iso;
  ended_at: Iso | null;
};
export type CampaignAttempt = CallAttempt & { contact_name: string; contact_phone: string; scheduled_call_id: Id };
export type Audience = { kind: "tomorrow_bookings" } | { kind: "contacts"; contact_ids: Id[] };
export type CallRule = {
  id: Id;
  agent_id: Id;
  agent_name: string;
  name: string;
  rrule: string;
  time_zone: string;
  purpose: string;
  audience: Audience;
  active: boolean;
  next_run_at: Iso | null;
  last_run_at: Iso | null;
  created_at: Iso;
};
export type CampaignWindow = { days: Weekday[]; start: string; end: string };
export type CampaignStatus = "draft" | "running" | "paused" | "done";
export type Campaign = {
  id: Id;
  name: string;
  agent_id: Id;
  agent_name: string;
  purpose: string;
  status: CampaignStatus;
  window: CampaignWindow;
  max_attempts: number;
  backoff_minutes: number[];
  starts_on: string | null;
  ends_on: string | null;
  created_at: Iso;
  updated_at: Iso;
};
export type CampaignCounts = {
  contacts: number;
  pending: number;
  scheduled: number;
  done: number;
  failed: number;
  blocked: number;
};
export type CampaignSummary = Campaign & { counts: CampaignCounts; answer_rate: number | null };
export type CampaignInput = {
  name: string;
  agent_id: Id;
  purpose: string;
  window: CampaignWindow;
  max_attempts: number;
  backoff_minutes: number[];
  starts_on?: string | null;
  ends_on?: string | null;
  contact_ids?: Id[];
  tag?: string;
};
export type ComplianceReason = "dnc" | "no_consent" | "outside_calling_hours" | "holiday";
export type ComplianceCheck = { allowed: boolean; reasons: ComplianceReason[]; next_allowed_at: Iso | null };
export type TickReport = {
  expanded_rules: number;
  claimed: number;
  dialled: number;
  blocked: number;
  expired_rings: number;
  retried: number;
  webhooks_sent: number;
};

// ---------------------------------------------------------------- integrations, webhooks, api keys
export type IntegrationKind =
  | "google_calendar" | "calcom" | "hubspot" | "webhook" | "twilio" | "deepgram" | "elevenlabs" | "openrouter"
  | "resend" | "speech";
export type Integration = {
  kind: IntegrationKind;
  name: string;
  category: "calendar" | "crm" | "telephony" | "speech" | "llm" | "messaging" | "webhook";
  enabled: boolean;
  status: "connected" | "off" | "error";
  configured: boolean;
  paid: boolean;
  config: Record<string, unknown>;
  last_error: string | null;
  description: string;
};
export const WEBHOOK_EVENTS = [
  "call.started", "call.ended", "call.extracted", "booking.created", "booking.cancelled", "booking.rescheduled",
  "callback.scheduled", "transfer.requested", "message.taken",
] as const;
export type WebhookEvent = (typeof WEBHOOK_EVENTS)[number] | "ping";
export type Webhook = {
  id: Id;
  url: string;
  events: WebhookEvent[];
  active: boolean;
  created_at: Iso;
  signing_secret_preview: string;
};
export type WebhookCreated = Webhook & { signing_secret: string };
export type WebhookDelivery = {
  id: Id;
  event: string;
  status: "pending" | "delivered" | "failed";
  attempts: number;
  last_status_code: number | null;
  created_at: Iso;
};
export type ApiKey = {
  id: Id;
  name: string;
  prefix: string;
  created_at: Iso;
  last_used_at: Iso | null;
  revoked_at: Iso | null;
};
export type ApiKeyCreated = ApiKey & { key: string };

// ---------------------------------------------------------------- analytics
export type Analytics = {
  totals: {
    calls: number;
    inbound: number;
    outbound: number;
    answered_rate: number;
    booked: number;
    transferred: number;
    callbacks: number;
    booking_rate: number;
    avg_duration_ms: number;
    p50_first_audio_ms: number | null;
    p95_first_audio_ms: number | null;
    tool_success_rate: number;
    interruptions: number;
  };
  daily: { date: string; calls: number; booked: number; transferred: number }[];
  outcomes: { outcome: Outcome; count: number }[];
  latency: { stt: number | null; llm: number | null; tool: number | null; tts: number | null; vad: number | null };
  tools: { tool: string; runs: number; ok_rate: number; p50_ms: number | null }[];
  hours: { hour: number; calls: number }[];
};

// ---------------------------------------------------------------- evaluations (SIMULATED)
export type EvalFamily = { family: string; count: number; description: string };
export type EvalMetrics = {
  task_completion: number;
  booking_accuracy: number;
  tool_call_accuracy: number;
  transfer_accuracy: number;
  compliance_blocks: number;
  callback_accuracy: number;
  interruption_recovery: number;
  double_bookings: number;
  by_family: Record<string, { passed: number; total: number }>;
};
export type EvalRun = {
  id: Id;
  status: "running" | "done" | "failed";
  brain: string;
  scenario_count: number;
  passed_count: number;
  metrics: Partial<EvalMetrics>;
  started_at: Iso;
  finished_at: Iso | null;
};
export type EvalResult = {
  scenario_id: string;
  family: string;
  passed: boolean;
  failure_reason: string | null;
  metrics: Record<string, unknown>;
};
export type EvalRunDetail = EvalRun & { results: EvalResult[] };
// speaker: "agent" | "caller" | "tool" | "barge_in"; caller: which pretend caller ("a", "b" in two-caller scenarios)
export type EvalTranscriptLine = { speaker: string; text: string; state?: string; tool?: string; caller?: string };
export type EvalResultDetail = EvalResult & { transcript: EvalTranscriptLine[] };
