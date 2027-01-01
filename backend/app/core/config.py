"""All settings in one place, read from the environment (or backend/.env locally).

Every provider is chosen by a name here, and the default for every one of them is free and offline:

    LLM_PROVIDER=rules        STT_PROVIDER=fake        TTS_PROVIDER=fake        TELEPHONY_PROVIDER=browser
    CALENDAR_PROVIDER=builtin SMS_PROVIDER=log         EMAIL_PROVIDER=log       AUTH_MODE=dev

A paid provider only switches on when you set both its name and its key. A misspelt name stops the app at
startup (pydantic refuses a value outside the Literal), so a typo can never silently fall back to something else.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    public_base_url: str = "http://localhost:8030"  # where Twilio and the browser reach this app

    # Postgres. Locally: the relay-pg Docker container (docs/DEPLOY.md). In production: Supabase's pooler URL.
    database_url: str = "postgresql+psycopg://relay:relay@localhost:55432/relay"
    db_pool_size: int = 5

    # Auth. dev = no login, every request is the dev user (local only; refused in production).
    auth_mode: Literal["dev", "supabase"] = "dev"
    supabase_url: str = ""
    supabase_publishable_key: str = ""  # public by design: the browser uses it to log in
    supabase_jwt_secret: SecretStr | None = None  # only for projects still on the legacy HS256 secret
    dev_user_email: str = "dev@relay.local"

    # Providers (see the module docstring).
    llm_provider: Literal["rules", "openrouter"] = "rules"
    llm_base_url: str = "https://openrouter.ai/api/v1"
    llm_api_key: SecretStr | None = None
    llm_model: str = "anthropic/claude-haiku-5.5"
    llm_max_cost_usd: float = 0.50

    stt_provider: Literal["fake", "speech", "deepgram"] = "fake"
    tts_provider: Literal["fake", "speech", "elevenlabs"] = "fake"
    speech_url: str = "http://localhost:8100"  # the earshot-speech service (Maya Transcribe + Maya 2)
    speech_token: SecretStr | None = None
    deepgram_api_key: SecretStr | None = None
    elevenlabs_api_key: SecretStr | None = None
    elevenlabs_voice_id: str = ""

    telephony_provider: Literal["browser", "twilio"] = "browser"
    twilio_account_sid: str = ""
    twilio_auth_token: SecretStr | None = None
    twilio_from_number: str = ""

    calendar_provider: Literal["builtin", "google", "calcom"] = "builtin"
    google_calendar_token: SecretStr | None = None
    google_calendar_id: str = "primary"
    calcom_api_key: SecretStr | None = None
    calcom_event_type_id: int | None = None  # the Cal.com event type bookings are created under

    sms_provider: Literal["log", "twilio"] = "log"
    email_provider: Literal["log", "resend"] = "log"
    resend_api_key: SecretStr | None = None
    email_from: str = "Relay <no-reply@relay.local>"

    # Scheduler. In production a Modal cron calls the tick every minute; locally the app can run it in a loop.
    scheduler_in_app: bool = False
    scheduler_interval_s: int = 30
    ring_timeout_s: int = 45  # a browser "pretend phone" that nobody answers in this time counts as no answer

    static_dir: Path = BACKEND_DIR / "static"  # the built React app (copied here by the Dockerfile / modal_app.py)

    def speech_headers(self) -> dict[str, str]:
        return {"x-speech-token": self.speech_token.get_secret_value()} if self.speech_token else {}


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if settings.environment == "production" and settings.auth_mode == "dev":
        raise RuntimeError("AUTH_MODE=dev is refused in production: set AUTH_MODE=supabase and SUPABASE_URL")
    return settings
