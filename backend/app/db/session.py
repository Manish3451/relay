"""The database connection: one async engine, and sessions that know which org they act for.

    request ── org id from the login ──► org_session(org_id) ── SET LOCAL ROLE relay_app
                                                                 SET LOCAL app.current_org = '<org id>' ──► queries
                                                                 │
                                       Postgres RLS policies read this setting: rows of other orgs are invisible,
                                       even if a repository forgot its WHERE org_id = ... (defence in depth).

    scheduler / call pipeline ──► system_session() ── SET LOCAL app.system = 'on' ──► may read every org
                                  (server code only; it sets org_id on rows from the agent or number, never the caller)

SET LOCAL lasts until the end of the transaction, so a pooled connection never leaks one org's setting to the next.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings


@lru_cache
def get_engine() -> AsyncEngine:
    s = get_settings()
    # prepare_threshold=None: Supabase's transaction pooler (pgbouncer) cannot keep prepared statements.
    return create_async_engine(
        s.database_url,
        pool_size=s.db_pool_size,
        pool_pre_ping=True,
        connect_args={"prepare_threshold": None},
    )


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), expire_on_commit=False)


@asynccontextmanager
async def org_session(org_id: uuid.UUID) -> AsyncIterator[AsyncSession]:
    """A transaction that can only see `org_id`'s rows. Commits on success, rolls back on error."""
    async with get_sessionmaker()() as session, session.begin():
        # relay_app has no BYPASSRLS (migration 0002): from here on the org_isolation policies apply.
        await session.execute(text("set local role relay_app"))
        await session.execute(text("select set_config('app.current_org', :org, true)"), {"org": str(org_id)})
        yield session


@asynccontextmanager
async def system_session() -> AsyncIterator[AsyncSession]:
    """A transaction for server code that works across orgs (scheduler, inbound routing, sign-up)."""
    async with get_sessionmaker()() as session, session.begin():
        await session.execute(text("select set_config('app.system', 'on', true)"))
        yield session
