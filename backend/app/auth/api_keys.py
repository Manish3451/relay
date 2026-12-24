"""Public API keys: `rk_live_<random>`. Only a SHA-256 hash is stored, so a database leak does not leak keys.

A high-entropy random key does not need a slow password hash (bcrypt): guessing 32 random bytes is hopeless,
and a fast hash keeps every API request quick.
"""

from __future__ import annotations

import hashlib
import secrets

PREFIX = "rk_live_"


def new_key() -> tuple[str, str, str]:
    """(full key shown once, prefix kept for the list, hash stored)."""
    key = PREFIX + secrets.token_urlsafe(32)
    return key, key[: len(PREFIX) + 4], hash_key(key)


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def looks_like_key(token: str | None) -> bool:
    return bool(token) and token.startswith(PREFIX)
