"""Picks the AuthVerifier from AUTH_MODE, once per process."""

from __future__ import annotations

from functools import lru_cache

from app.auth.dev import DevVerifier
from app.auth.port import AuthVerifier
from app.auth.supabase import SupabaseVerifier
from app.core.config import get_settings


@lru_cache
def get_verifier() -> AuthVerifier:
    s = get_settings()
    if s.auth_mode == "dev":
        return DevVerifier(s.dev_user_email)
    secret = s.supabase_jwt_secret.get_secret_value() if s.supabase_jwt_secret else None
    return SupabaseVerifier(s.supabase_url, jwt_secret=secret)
