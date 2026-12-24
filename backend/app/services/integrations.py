"""Integrations: what each provider is, whether its keys are present, and whether it is switched on for the org.

Secrets never go through this API. Keys live in the environment (the Modal secret "relay-app" in production);
the dashboard only shows whether they are there. A paid provider cannot be switched on without its keys, so
nothing can start spending money by accident from a click.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.models import INTEGRATION_KINDS, Integration, Webhook


@dataclass(frozen=True)
class Kind:
    kind: str
    name: str
    category: str
    paid: bool
    description: str
    needs: tuple[str, ...]  # environment variables it needs
    configured: Callable[[Settings], bool]


def _set(*values: Any) -> bool:
    return all(bool(v) for v in values)


CATALOG: dict[str, Kind] = {k.kind: k for k in (
    Kind("google_calendar", "Google Calendar", "calendar", False,
         "Bookings are written to Relay first (the database is the referee), then copied to Google Calendar.",
         ("GOOGLE_CALENDAR_TOKEN",), lambda s: _set(s.google_calendar_token)),
    Kind("calcom", "Cal.com", "calendar", False, "Use Cal.com availability and push bookings to it.",
         ("CALCOM_API_KEY",), lambda s: _set(s.calcom_api_key)),
    Kind("hubspot", "HubSpot-style CRM", "crm", False,
         "Mirror contacts and call outcomes to a CRM. The built-in contacts are used until an adapter is added.",
         ("HUBSPOT_TOKEN",), lambda s: False),
    Kind("webhook", "Webhooks", "webhook", False, "Signed POSTs to your own system on call and booking events.",
         (), lambda s: True),
    Kind("twilio", "Twilio voice and SMS", "telephony", True, "Real phone numbers, outbound calls and text messages.",
         ("TELEPHONY_PROVIDER=twilio", "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN"),
         lambda s: s.telephony_provider == "twilio" and _set(s.twilio_account_sid, s.twilio_auth_token)),
    Kind("deepgram", "Deepgram speech to text", "speech", True, "Hosted speech recognition, instead of our own model.",
         ("STT_PROVIDER=deepgram", "DEEPGRAM_API_KEY"), lambda s: _set(s.deepgram_api_key)),
    Kind("elevenlabs", "ElevenLabs voices", "speech", True, "Hosted text to speech, instead of our own model.",
         ("TTS_PROVIDER=elevenlabs", "ELEVENLABS_API_KEY"), lambda s: _set(s.elevenlabs_api_key)),
    Kind("speech", "Self-hosted speech (Maya)", "speech", True,
         "Our own speech models on a rented GPU (Modal). Costs GPU minutes while a call is live.",
         ("STT_PROVIDER=speech", "TTS_PROVIDER=speech", "SPEECH_URL"),
         lambda s: "speech" in (s.stt_provider, s.tts_provider) and _set(s.speech_url)),
    Kind("openrouter", "Language model (OpenRouter)", "llm", True,
         "A hosted model drives the conversation. Off: the free, offline rule brain does.",
         ("LLM_PROVIDER=openrouter", "LLM_API_KEY"), lambda s: _set(s.llm_api_key)),
    Kind("resend", "Email (Resend)", "messaging", True, "Booking confirmations by email. Off: logged, not sent.",
         ("EMAIL_PROVIDER=resend", "RESEND_API_KEY"), lambda s: _set(s.resend_api_key)),
)}
assert set(CATALOG) == set(INTEGRATION_KINDS)


def _kind(kind: str) -> Kind:
    if kind not in CATALOG:
        raise AppError("not_found", f"No integration called {kind!r}.", status=404)
    return CATALOG[kind]


async def list_all(session: AsyncSession, org_id: uuid.UUID) -> list[dict[str, Any]]:
    settings = get_settings()
    rows = {r.kind: r for r in await session.scalars(select(Integration).where(Integration.org_id == org_id))}
    hooks = await session.scalar(select(Webhook.id).where(Webhook.org_id == org_id, Webhook.active.is_(True)).limit(1))
    out = []
    for k in CATALOG.values():
        row = rows.get(k.kind)
        enabled = row.enabled if row else (k.kind == "webhook" and hooks is not None)
        configured = k.configured(settings)
        status = row.status if row else ("connected" if enabled and configured else "off")
        out.append({"kind": k.kind, "name": k.name, "category": k.category, "enabled": enabled, "status": status,
                    "configured": configured, "paid": k.paid, "config": row.config if row else {},
                    "last_error": row.last_error if row else None, "description": k.description,
                    "needs": list(k.needs)})
    return out


async def put(session: AsyncSession, org_id: uuid.UUID, kind: str, enabled: bool,
              config: dict[str, Any]) -> dict[str, Any]:
    k = _kind(kind)
    configured = k.configured(get_settings())
    if enabled and not configured:
        code = "paid_provider_off" if k.paid else "not_configured"
        raise AppError(code, f"{k.name} needs {', '.join(k.needs)} in the server environment first.", status=409)
    row = await session.scalar(select(Integration).where(Integration.org_id == org_id, Integration.kind == kind))
    if row is None:
        row = Integration(org_id=org_id, kind=kind)
        session.add(row)
    row.enabled, row.config = enabled, config
    row.status = "connected" if enabled else "off"
    row.last_error = None
    await session.flush()
    return next(i for i in await list_all(session, org_id) if i["kind"] == kind)


def test(kind: str) -> dict[str, Any]:
    """A check that never spends money: are the keys present? (No request is sent to the provider.)"""
    k = _kind(kind)
    if k.configured(get_settings()):
        return {"ok": True, "message": f"{k.name}: keys are present. No paid request was made to check them."}
    missing = ", ".join(k.needs) or "nothing"
    return {"ok": False, "message": f"{k.name} is off: set {missing} in the server environment."}
