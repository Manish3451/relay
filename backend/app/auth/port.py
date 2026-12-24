"""The auth port: "who does this token belong to?" The rest of the app never knows which login provider is used.

    token ──► AuthVerifier.verify(token) ──► AuthUser | None
                 │
                 ├ DevVerifier       AUTH_MODE=dev       no login; local only (refused in production)
                 └ SupabaseVerifier  AUTH_MODE=supabase  checks the Supabase JWT signature locally
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class AuthUser:
    id: uuid.UUID  # Supabase's auth user id (JWT `sub`), also users.id
    email: str
    name: str = ""


class AuthVerifier(Protocol):
    def verify(self, token: str | None) -> AuthUser | None:
        """The user this token proves, or None. Blocking (may fetch keys once): call from a thread in async code."""
        ...
