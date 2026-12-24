"""Dev login: no password, no provider. Every request is the dev user, or `dev:<email>` picks another one
(handy for trying two people in two orgs locally, and for tests). Refused in production by app/core/config.py.
"""

from __future__ import annotations

import uuid

from app.auth.port import AuthUser

_NAMESPACE = uuid.UUID("6f1c2d0e-4b7a-4c55-9a51-7e0d2b3c4f10")


def dev_user(email: str) -> AuthUser:
    """The same email always gives the same user id, so dev data survives restarts."""
    email = email.strip().lower()
    return AuthUser(id=uuid.uuid5(_NAMESPACE, email), email=email, name=email.split("@")[0].title())


class DevVerifier:
    def __init__(self, default_email: str):
        self.default_email = default_email

    def verify(self, token: str | None) -> AuthUser | None:
        if token and token.startswith("dev:") and "@" in token:
            return dev_user(token[4:])
        return dev_user(self.default_email)
