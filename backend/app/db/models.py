"""Every table, as SQLAlchemy classes. This file is the schema contract; migrations/ creates it in Postgres.

    orgs ─┬─< memberships >── users             invites (email → membership on first login)
          ├─< agents ─< agent_versions          (draft spec in agents.draft; frozen copies per publish)
          ├─< kb_documents ─< kb_chunks         (text + 256-d hashed vector + full-text index)
          ├─< phone_numbers ─► agents
          ├─< contacts                          (E.164 phone, time zone, outbound consent)
          ├─  calendar_settings (1 row) ─ services ─ resources
          ├─< bookings ─► contact, resource, service, call      (no-overlap + idempotency rules in Postgres)
          ├─< calls ─┬─< turns                  (per-turn text, state and stage latencies)
          │          └─< tool_runs              (every tool call: input, output, ok, ms)
          ├─< campaigns ─< campaign_contacts    call_rules (RRULE)
          ├─< scheduled_calls ─< call_attempts  (one attempt number is dialled at most once)
          ├─< dnc_numbers  messages  integrations  webhooks ─< webhook_deliveries  api_keys
          └─< eval_runs ─< eval_results

Every table but users carries org_id; RLS policies in the migrations filter on it.
Status columns are plain text with a CHECK listing the allowed values (the tuples below), so adding a value is a
one-line migration and the API can share the same tuples.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

EMBEDDING_DIM = 256  # app/kb/embed.py: hashed bag of words; free and offline

ROLES = ("owner", "admin", "member", "viewer")
AGENT_TEMPLATES = ("booking", "reminder", "support", "order", "custom")
AGENT_STATUSES = ("draft", "live", "paused")
KB_STATUSES = ("pending", "indexed", "failed")
NUMBER_PROVIDERS = ("browser", "twilio")
NUMBER_STATUSES = ("active", "released")
BOOKING_STATUSES = ("confirmed", "cancelled")
SYNC_STATUSES = ("local", "pushed", "pending_push", "failed")
CALL_DIRECTIONS = ("inbound", "outbound")
CALL_CHANNELS = ("browser", "twilio", "simulated")
CALL_STATUSES = ("ringing", "live", "ended", "failed")
CALL_OUTCOMES = ("booked", "rescheduled", "cancelled", "transferred", "callback_scheduled", "message_taken",
                 "info_given", "no_action", "wrong_number", "voicemail", "failed")
SPEAKERS = ("agent", "caller")
CAMPAIGN_STATUSES = ("draft", "running", "paused", "done")
CAMPAIGN_CONTACT_STATUSES = ("pending", "scheduled", "done", "failed", "blocked")
SCHEDULE_SOURCES = ("one_off", "rule", "campaign", "callback", "reminder", "follow_up")
SCHEDULE_STATUSES = ("scheduled", "calling", "done", "no_answer", "busy", "retrying", "blocked", "failed", "cancelled")
ATTEMPT_RESULTS = ("ringing", "answered", "no_answer", "busy", "blocked", "failed")
MESSAGE_CHANNELS = ("sms", "email")
MESSAGE_STATUSES = ("sent", "logged_not_sent", "failed")
INTEGRATION_KINDS = ("google_calendar", "calcom", "hubspot", "webhook", "twilio", "deepgram", "elevenlabs",
                     "openrouter", "resend", "speech")
INTEGRATION_STATUSES = ("connected", "off", "error")
DELIVERY_STATUSES = ("pending", "delivered", "failed")
EVAL_STATUSES = ("running", "done", "failed")


def _check(column: str, values: tuple[str, ...]) -> CheckConstraint:
    allowed = ", ".join(f"'{v}'" for v in values)
    return CheckConstraint(f"{column} in ({allowed})", name=f"{column}_allowed")


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSONB, list[Any]: JSONB}


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
                         server_default=text("gen_random_uuid()"))


def _org_fk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("orgs.id", ondelete="CASCADE"), index=True)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _updated() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


# ---------------------------------------------------------------- tenants and people
class Org(Base):
    __tablename__ = "orgs"
    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    time_zone: Mapped[str] = mapped_column(String(64), default="UTC")
    created_at: Mapped[datetime] = _created()


class User(Base):
    """A person who can log in. id is Supabase's auth user id (the JWT `sub`), so no password lives here."""

    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = _created()


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("org_id", "user_id"), _check("role", ROLES))
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"),
                                               index=True)
    role: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = _created()


class Invite(Base):
    __tablename__ = "invites"
    __table_args__ = (UniqueConstraint("org_id", "email"), _check("role", ROLES))
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    email: Mapped[str] = mapped_column(String(320), index=True)
    role: Mapped[str] = mapped_column(String(16))
    invited_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class ApiKey(Base):
    """A key for the public API. Only a SHA-256 hash is stored; the key itself is shown once."""

    __tablename__ = "api_keys"
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    name: Mapped[str] = mapped_column(String(120))
    prefix: Mapped[str] = mapped_column(String(16))  # "rk_live_ab12": enough to recognise it in the list
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


# ---------------------------------------------------------------- agents and knowledge
class Agent(Base):
    """An agent. `draft` holds the editable AgentSpec (app/schemas/agent_spec.py); publish freezes a copy."""

    __tablename__ = "agents"
    __table_args__ = (_check("template", AGENT_TEMPLATES), _check("status", AGENT_STATUSES))
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    name: Mapped[str] = mapped_column(String(120))
    template: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="draft")
    draft: Mapped[dict[str, Any]] = mapped_column(JSONB)
    published_version: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class AgentVersion(Base):
    __tablename__ = "agent_versions"
    __table_args__ = (UniqueConstraint("agent_id", "version"),)
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    agent_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("agents.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    spec: Mapped[dict[str, Any]] = mapped_column(JSONB)
    note: Mapped[str] = mapped_column(String(240), default="")
    published_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = _created()


class KbDocument(Base):
    __tablename__ = "kb_documents"
    __table_args__ = (_check("status", KB_STATUSES),)
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    agent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("agents.id",
                                                                                     ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(400), default="text")  # "text", or the URL / file name it came from
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class KbChunk(Base):
    __tablename__ = "kb_chunks"
    __table_args__ = (Index("kb_chunks_tsv", "tsv", postgresql_using="gin"),)
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("kb_documents.id",
                                                                                 ondelete="CASCADE"), index=True)
    ord: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))
    # Filled by Postgres itself (a generated column), never by the app.
    tsv: Mapped[Any] = mapped_column(TSVECTOR, Computed("to_tsvector('english', text)", persisted=True))


# ---------------------------------------------------------------- numbers and contacts
class PhoneNumber(Base):
    __tablename__ = "phone_numbers"
    __table_args__ = (_check("provider", NUMBER_PROVIDERS), _check("status", NUMBER_STATUSES))
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    e164: Mapped[str] = mapped_column(String(20), unique=True)
    label: Mapped[str] = mapped_column(String(120), default="")
    provider: Mapped[str] = mapped_column(String(16))
    provider_sid: Mapped[str | None] = mapped_column(String(64))
    agent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("agents.id",
                                                                                     ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = _created()


class Contact(Base):
    __tablename__ = "contacts"
    __table_args__ = (UniqueConstraint("org_id", "phone_e164"),)
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    name: Mapped[str] = mapped_column(String(120), default="")
    phone_e164: Mapped[str] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(320))
    time_zone: Mapped[str | None] = mapped_column(String(64))  # None = the org's calendar time zone
    consent_outbound: Mapped[bool] = mapped_column(Boolean, default=False)
    tags: Mapped[list[str]] = mapped_column(ARRAY(String(40)), default=list, server_default="{}")
    notes: Mapped[str] = mapped_column(Text, default="")
    last_called_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class DncNumber(Base):
    __tablename__ = "dnc_numbers"
    __table_args__ = (UniqueConstraint("org_id", "phone_e164"),)
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    phone_e164: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(String(240), default="")
    added_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = _created()


# ---------------------------------------------------------------- calendar and bookings
class CalendarSettings(Base):
    """One row per org.

    business_hours: {"mon": [["09:00", "17:00"]], "tue": [...], ... "sun": []}   (local time in time_zone)
    calling_hours:  {"start": "09:00", "end": "20:00", "days": ["mon", ..., "sat"]}  (outbound, contact's zone)
    holidays:       ["2026-12-25", ...]
    """

    __tablename__ = "calendar_settings"
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("orgs.id", ondelete="CASCADE"),
                                              primary_key=True)
    time_zone: Mapped[str] = mapped_column(String(64), default="UTC")
    business_hours: Mapped[dict[str, Any]] = mapped_column(JSONB)
    calling_hours: Mapped[dict[str, Any]] = mapped_column(JSONB)
    slot_minutes: Mapped[int] = mapped_column(Integer, default=30)  # step between offered start times
    buffer_minutes: Mapped[int] = mapped_column(Integer, default=0)  # default gap after a booking
    horizon_days: Mapped[int] = mapped_column(Integer, default=30)  # how far ahead callers may book
    min_notice_minutes: Mapped[int] = mapped_column(Integer, default=60)
    holidays: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    updated_at: Mapped[datetime] = _updated()


class Service(Base):
    __tablename__ = "services"
    __table_args__ = (UniqueConstraint("org_id", "name"),)
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    name: Mapped[str] = mapped_column(String(120))
    duration_minutes: Mapped[int] = mapped_column(Integer)
    buffer_minutes: Mapped[int | None] = mapped_column(Integer)  # None = calendar_settings.buffer_minutes
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _created()


class Resource(Base):
    """Who or what is booked: a technician, a chair, a room. Free slots are computed, not stored
    (business hours minus bookings), so there is no second copy of the truth to drift."""

    __tablename__ = "resources"
    __table_args__ = (UniqueConstraint("org_id", "name"),)
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(32), default="person")
    service_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(UUID(as_uuid=True)), default=list,
                                                         server_default="{}")  # empty = every service
    working_hours: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # None = calendar business hours
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _created()


class Booking(Base):
    """A booking. The migration adds the two rules that make bookings safe:
    no_overlap  EXCLUDE USING gist (resource_id WITH =, tstzrange(starts_at, ends_at) WITH &&)
                WHERE status <> 'cancelled'
    one_per_key UNIQUE (org_id, idempotency_key)"""

    __tablename__ = "bookings"
    __table_args__ = (
        UniqueConstraint("org_id", "idempotency_key", name="one_per_key"),
        CheckConstraint("ends_at > starts_at", name="ends_after_start"),
        _check("status", BOOKING_STATUSES),
        _check("sync_status", SYNC_STATUSES),
        Index("bookings_org_starts", "org_id", "starts_at"),
    )
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("contacts.id"), index=True)
    resource_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("resources.id"))
    service_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("services.id"))
    call_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("calls.id",
                                                                                    ondelete="SET NULL"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # includes the buffer
    status: Mapped[str] = mapped_column(String(16), default="confirmed")
    sync_status: Mapped[str] = mapped_column(String(16), default="local")
    external_ref: Mapped[str | None] = mapped_column(String(200))
    idempotency_key: Mapped[str] = mapped_column(String(64))
    rescheduled_from: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    notes: Mapped[str] = mapped_column(Text, default="")
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


# ---------------------------------------------------------------- calls and traces
class Call(Base):
    __tablename__ = "calls"
    __table_args__ = (
        _check("direction", CALL_DIRECTIONS),
        _check("channel", CALL_CHANNELS),
        _check("status", CALL_STATUSES),
        CheckConstraint("outcome is null or outcome in (" + ", ".join(f"'{v}'" for v in CALL_OUTCOMES) + ")",
                        name="outcome_allowed"),
        Index("calls_org_started", "org_id", "started_at"),
    )
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    number: Mapped[int] = mapped_column(Integer, server_default=text("nextval('call_number_seq')"))  # "Call 4821"
    agent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("agents.id",
                                                                                     ondelete="SET NULL"))
    agent_version: Mapped[int | None] = mapped_column(Integer)  # None = a test call on the draft
    direction: Mapped[str] = mapped_column(String(16))
    channel: Mapped[str] = mapped_column(String(16))
    from_number: Mapped[str] = mapped_column(String(20), default="")
    to_number: Mapped[str] = mapped_column(String(20), default="")
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("contacts.id",
                                                                                       ondelete="SET NULL"))
    scheduled_call_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(16), default="live")
    state: Mapped[str] = mapped_column(String(32), default="greet")  # the flow state now (live monitor)
    outcome: Mapped[str | None] = mapped_column(String(32))
    summary: Mapped[str] = mapped_column(Text, default="")
    provider_sid: Mapped[str | None] = mapped_column(String(64))
    is_test: Mapped[bool] = mapped_column(Boolean, default=False)
    extraction: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # the call → JSON (app/postcall/extract.py)
    started_at: Mapped[datetime] = _created()
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)


class Turn(Base):
    """One thing said. Latencies (ms) are filled on agent turns: caller stops → first audio =
    vad_ms + stt_ms + llm_ms + tool_ms + tts_ms, recorded separately so the waterfall shows where time went."""

    __tablename__ = "turns"
    __table_args__ = (UniqueConstraint("call_id", "idx"), _check("speaker", SPEAKERS))
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    call_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("calls.id", ondelete="CASCADE"))
    idx: Mapped[int] = mapped_column(Integer)
    speaker: Mapped[str] = mapped_column(String(8))
    text: Mapped[str] = mapped_column(Text)
    heard_text: Mapped[str | None] = mapped_column(Text)  # agent turn cut by barge-in: what the caller heard
    state: Mapped[str] = mapped_column(String(32))
    at_ms: Mapped[int] = mapped_column(Integer, default=0)  # offset from call start
    vad_ms: Mapped[int | None] = mapped_column(Integer)
    stt_ms: Mapped[int | None] = mapped_column(Integer)
    llm_ms: Mapped[int | None] = mapped_column(Integer)
    tool_ms: Mapped[int | None] = mapped_column(Integer)
    tts_ms: Mapped[int | None] = mapped_column(Integer)
    first_audio_ms: Mapped[int | None] = mapped_column(Integer)
    interrupted: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()


class ToolRun(Base):
    __tablename__ = "tool_runs"
    __table_args__ = (Index("tool_runs_call", "call_id"),)
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    call_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("calls.id",
                                                                                    ondelete="CASCADE"))
    turn_idx: Mapped[int | None] = mapped_column(Integer)
    tool: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(32), default="")
    input: Mapped[dict[str, Any]] = mapped_column(JSONB)
    output: Mapped[dict[str, Any]] = mapped_column(JSONB)
    ok: Mapped[bool] = mapped_column(Boolean)
    error: Mapped[str | None] = mapped_column(Text)
    ms: Mapped[int] = mapped_column(Integer, default=0)
    idempotency_key: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = _created()


# ---------------------------------------------------------------- outbound: campaigns, rules, schedule
class Campaign(Base):
    """window: {"days": ["tue", "wed", "thu"], "start": "10:00", "end": "17:00"} in each contact's time zone."""

    __tablename__ = "campaigns"
    __table_args__ = (_check("status", CAMPAIGN_STATUSES),)
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    name: Mapped[str] = mapped_column(String(120))
    agent_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("agents.id"))
    purpose: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="draft")
    window: Mapped[dict[str, Any]] = mapped_column(JSONB)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    backoff_minutes: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=lambda: [15, 60, 1440])
    starts_on: Mapped[date | None] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class CampaignContact(Base):
    __tablename__ = "campaign_contacts"
    __table_args__ = (UniqueConstraint("campaign_id", "contact_id"), _check("status", CAMPAIGN_CONTACT_STATUSES))
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    campaign_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("campaigns.id",
                                                                                 ondelete="CASCADE"))
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("contacts.id",
                                                                                ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(16), default="pending")
    scheduled_call_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class CallRule(Base):
    """A recurring rule. rrule is RFC 5545 text ("FREQ=WEEKLY;BYDAY=MO;BYHOUR=9;BYMINUTE=0"), read in time_zone.
    audience: {"kind": "tomorrow_bookings"} or {"kind": "contacts", "contact_ids": [...]}."""

    __tablename__ = "call_rules"
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    agent_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("agents.id"))
    name: Mapped[str] = mapped_column(String(120))
    rrule: Mapped[str] = mapped_column(String(400))
    time_zone: Mapped[str] = mapped_column(String(64), default="UTC")
    purpose: Mapped[str] = mapped_column(Text, default="")
    audience: Mapped[dict[str, Any]] = mapped_column(JSONB)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class ScheduledCall(Base):
    __tablename__ = "scheduled_calls"
    __table_args__ = (
        _check("source", SCHEDULE_SOURCES),
        _check("status", SCHEDULE_STATUSES),
        UniqueConstraint("org_id", "dedupe_key", name="scheduled_once"),  # a rule run never creates a row twice
        Index("scheduled_due", "status", "due_at"),
    )
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    agent_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("agents.id"))
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("contacts.id",
                                                                                ondelete="CASCADE"))
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(16))
    source_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # campaign / rule / call / booking
    purpose: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="scheduled")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    backoff_minutes: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=lambda: [15, 60, 1440])
    last_reason: Mapped[str | None] = mapped_column(String(240))  # "blocked: DNC", "busy", ...
    dedupe_key: Mapped[str | None] = mapped_column(String(128))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class CallAttempt(Base):
    __tablename__ = "call_attempts"
    __table_args__ = (UniqueConstraint("scheduled_call_id", "attempt_no", name="one_dial_per_attempt"),
                      _check("result", ATTEMPT_RESULTS))
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    scheduled_call_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("scheduled_calls.id",
                                                                                       ondelete="CASCADE"))
    attempt_no: Mapped[int] = mapped_column(Integer)
    result: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(String(240))
    call_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("calls.id",
                                                                                    ondelete="SET NULL"))
    ring_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # browser pretend phone
    started_at: Mapped[datetime] = _created()
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---------------------------------------------------------------- after the call: messages, integrations, webhooks
class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (_check("channel", MESSAGE_CHANNELS), _check("status", MESSAGE_STATUSES))
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    call_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("calls.id",
                                                                                    ondelete="SET NULL"))
    booking_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("bookings.id",
                                                                                       ondelete="SET NULL"))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("contacts.id",
                                                                                       ondelete="SET NULL"))
    channel: Mapped[str] = mapped_column(String(8))
    to: Mapped[str] = mapped_column(String(320))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16))
    provider: Mapped[str] = mapped_column(String(32))
    provider_id: Mapped[str | None] = mapped_column(String(120))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()


class Integration(Base):
    """A provider switched on for an org. config holds non-secret settings only; secrets stay in the
    environment (Modal secret) or Supabase Vault, and secret_ref names where."""

    __tablename__ = "integrations"
    __table_args__ = (UniqueConstraint("org_id", "kind"), _check("kind", INTEGRATION_KINDS),
                      _check("status", INTEGRATION_STATUSES))
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    kind: Mapped[str] = mapped_column(String(32))
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    secret_ref: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(16), default="off")
    last_error: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = _updated()


class Webhook(Base):
    """An endpoint of the business's own system. Payloads are signed with HMAC-SHA256 using signing_secret
    (shown to the business so it can check the signature, like Stripe's webhook secrets)."""

    __tablename__ = "webhooks"
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    url: Mapped[str] = mapped_column(String(800))
    events: Mapped[list[str]] = mapped_column(ARRAY(String(64)))  # "call.ended", "booking.created", ...
    signing_secret: Mapped[str] = mapped_column(String(80))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _created()


class WebhookDelivery(Base):
    __tablename__ = "webhook_deliveries"
    __table_args__ = (_check("status", DELIVERY_STATUSES), Index("deliveries_pending", "status", "next_attempt_at"))
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    webhook_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("webhooks.id",
                                                                                ondelete="CASCADE"))
    event: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_status_code: Mapped[int | None] = mapped_column(Integer)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


# ---------------------------------------------------------------- evaluations (SIMULATED calls)
class EvalRun(Base):
    __tablename__ = "eval_runs"
    __table_args__ = (_check("status", EVAL_STATUSES),)
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    status: Mapped[str] = mapped_column(String(16), default="running")
    brain: Mapped[str] = mapped_column(String(64))  # "rules" or the LLM model name
    scenario_count: Mapped[int] = mapped_column(Integer, default=0)
    passed_count: Mapped[int] = mapped_column(Integer, default=0)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    started_at: Mapped[datetime] = _created()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EvalResult(Base):
    __tablename__ = "eval_results"
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = _org_fk()
    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("eval_runs.id", ondelete="CASCADE"),
                                              index=True)
    scenario_id: Mapped[str] = mapped_column(String(80))
    family: Mapped[str] = mapped_column(String(40))
    passed: Mapped[bool] = mapped_column(Boolean)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    failure_reason: Mapped[str | None] = mapped_column(Text)
    transcript: Mapped[list[Any]] = mapped_column(JSONB, default=list)
