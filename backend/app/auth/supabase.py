"""Supabase login check, without a network call per request (adapted from Earshot's core/auth.py).

    browser ── email/password or Google ──► Supabase ──► a signed token (JWT): {sub, email, exp, aud, iss}
    browser ── Authorization: Bearer <JWT> ──► SupabaseVerifier.verify ──► AuthUser, or None
                       │ new projects: asymmetric keys (ES256/RS256), the PUBLIC key fetched once from
                       │   <SUPABASE_URL>/auth/v1/.well-known/jwks.json and cached
                       └ older projects: the shared HS256 secret (SUPABASE_JWT_SECRET)

A token cannot be forged without Supabase's private key (or the secret), so a valid signature, a future expiry,
the right issuer and audience "authenticated" (a logged-in user, not the public anon key) are proof enough.
"""

from __future__ import annotations

import uuid
from typing import Any

import jwt

from app.auth.port import AuthUser


class SupabaseVerifier:
    def __init__(self, supabase_url: str, jwt_secret: str | None = None, jwks: Any = None):
        if not supabase_url:
            raise RuntimeError("AUTH_MODE=supabase needs SUPABASE_URL")
        self.issuer = supabase_url.rstrip("/") + "/auth/v1"
        self.jwt_secret = jwt_secret
        # PyJWKClient caches the keys; a token with an unknown key id (Supabase rotated keys) fetches again.
        self.jwks = jwks or jwt.PyJWKClient(self.issuer + "/.well-known/jwks.json", cache_keys=True, timeout=10)

    def _claims(self, token: str) -> dict[str, Any]:
        alg = jwt.get_unverified_header(token).get("alg")
        if alg == "HS256":
            if not self.jwt_secret:
                raise jwt.InvalidTokenError("HS256 token but no SUPABASE_JWT_SECRET configured")
            key: Any = self.jwt_secret
            algorithms = ["HS256"]
        else:
            key = self.jwks.get_signing_key_from_jwt(token).key
            algorithms = ["ES256", "RS256"]
        return jwt.decode(token, key, algorithms=algorithms, audience="authenticated", issuer=self.issuer)

    def verify(self, token: str | None) -> AuthUser | None:
        if not token:
            return None
        try:
            claims = self._claims(token)
            user_id = uuid.UUID(claims["sub"])
        except (jwt.PyJWTError, ValueError, KeyError):
            return None
        meta = claims.get("user_metadata") or {}
        name = meta.get("full_name") or meta.get("name") or ""
        return AuthUser(id=user_id, email=(claims.get("email") or "").lower(), name=name)
