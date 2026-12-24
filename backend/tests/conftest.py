"""Test setup: a real Postgres (the relay-pg container), migrated from scratch once per test run.

Each builder / CI job can point TEST_DATABASE_URL at its own database so parallel runs never collide.
Tests that touch the database ask for the `db` fixture (every table emptied first) or `org` (one fresh org).
"""

from __future__ import annotations

import os
import uuid

os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://relay:relay@localhost:55432/relay_test")
os.environ["ENVIRONMENT"] = "test"
os.environ.setdefault("AUTH_MODE", "dev")
for _provider in ("LLM_PROVIDER", "STT_PROVIDER", "TTS_PROVIDER", "TELEPHONY_PROVIDER", "CALENDAR_PROVIDER",
                  "SMS_PROVIDER", "EMAIL_PROVIDER"):
    os.environ.pop(_provider, None)  # tests always run on the free, offline defaults

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from app.core.config import BACKEND_DIR  # noqa: E402
from app.db.models import Base, Org  # noqa: E402
from app.db.session import system_session  # noqa: E402


@pytest.fixture(scope="session")
def migrated() -> None:
    """Drop everything and run every migration, so tests use exactly the production schema."""
    url = os.environ["DATABASE_URL"]
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("drop schema if exists public cascade"))
        conn.execute(text("create schema public"))
    engine.dispose()
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    os.environ["ALEMBIC_DATABASE_URL"] = url
    command.upgrade(cfg, "head")


@pytest.fixture
async def db(migrated: None) -> None:
    """Every table empty before the test."""
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    async with system_session() as s:
        await s.execute(text(f"truncate {tables} restart identity cascade"))


@pytest.fixture
async def org(db: None) -> uuid.UUID:
    """One fresh org; returns its id."""
    async with system_session() as s:
        o = Org(name="Test Org", slug=f"test-{uuid.uuid4().hex[:8]}", time_zone="America/New_York")
        s.add(o)
        await s.flush()
        return o.id


@pytest.fixture
async def client(db: None):
    """An HTTP client for the whole app (AUTH_MODE=dev: requests are the dev user). Use `X-Org-Id` to pick an org."""
    from httpx import ASGITransport, AsyncClient

    from app.main import create_app

    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://test") as c:
        yield c


@pytest.fixture
async def org_headers(client) -> dict[str, str]:
    """Creates an org for the dev user through the API (owner) and returns headers that select it.
    Use `dev_headers(email)` for a second person."""
    r = await client.post("/v1/orgs", json={"name": "Northfield Test", "time_zone": "America/New_York"})
    assert r.status_code == 201, r.text
    return {"X-Org-Id": r.json()["id"]}


def dev_headers(email: str, org_id: str | None = None) -> dict[str, str]:
    """Headers for another dev user (AUTH_MODE=dev accepts `dev:<email>` as the token)."""
    headers = {"Authorization": f"Bearer dev:{email}"}
    if org_id:
        headers["X-Org-Id"] = org_id
    return headers
