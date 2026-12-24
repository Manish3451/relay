"""Open endpoints: is the app alive, and how should the browser log in?"""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import get_sessionmaker

router = APIRouter(prefix="/api", tags=["health"])


class Health(BaseModel):
    ok: bool
    db: bool
    providers: dict[str, str]


class PublicConfig(BaseModel):
    auth_mode: str
    supabase_url: str
    supabase_publishable_key: str
    environment: str


@router.get("/health", response_model=Health)
async def health() -> Health:
    s = get_settings()
    try:
        async with get_sessionmaker()() as session:
            await session.execute(text("select 1"))
        db_ok = True
    except Exception:  # noqa: BLE001 - health must answer even when the database is down
        db_ok = False
    providers = {"llm": s.llm_provider, "stt": s.stt_provider, "tts": s.tts_provider,
                 "telephony": s.telephony_provider, "calendar": s.calendar_provider,
                 "sms": s.sms_provider, "email": s.email_provider}
    return Health(ok=db_ok, db=db_ok, providers=providers)


@router.get("/config", response_model=PublicConfig)
async def config() -> PublicConfig:
    """What the browser needs before login. Only public values: the publishable key is public by design."""
    s = get_settings()
    return PublicConfig(auth_mode=s.auth_mode, supabase_url=s.supabase_url,
                        supabase_publishable_key=s.supabase_publishable_key, environment=s.environment)
