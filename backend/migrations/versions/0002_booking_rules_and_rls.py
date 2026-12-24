"""The rules Postgres enforces itself: no double booking, and every org sees only its own rows (RLS).

    1. no_overlap   two live bookings of one resource may not overlap in time (exclusion constraint)
       (one_per_key, the idempotency rule, is a plain UNIQUE created in 0001)
    2. relay_app    a role without superuser or BYPASSRLS. Request transactions run `SET LOCAL ROLE relay_app`
                    (app/db/session.py), so the policies below apply even if the login role is a superuser.
    3. org_isolation on every table with org_id: visible only if org_id = app.current_org, or app.system = 'on'
       (server code: scheduler, inbound routing, sign-up).
    4. On Supabase (an `auth` schema exists) a second policy lets a logged-in user's own JWT read their orgs'
       rows directly (auth.uid() → memberships), so even a direct Supabase client cannot cross orgs.

Revision ID: 0002
Revises: 0001
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels = None
depends_on = None

ORG_TABLES = (
    "memberships", "invites", "api_keys", "agents", "agent_versions", "kb_documents", "kb_chunks", "phone_numbers",
    "contacts", "dnc_numbers", "calendar_settings", "services", "resources", "bookings", "calls", "turns",
    "tool_runs", "campaigns", "campaign_contacts", "call_rules", "scheduled_calls", "call_attempts", "messages",
    "integrations", "webhooks", "webhook_deliveries", "eval_runs", "eval_results",
)


def upgrade() -> None:
    op.execute("""
        alter table bookings add constraint no_overlap
          exclude using gist (resource_id with =, tstzrange(starts_at, ends_at) with &&)
          where (status <> 'cancelled')
    """)

    op.execute("""
        do $$ begin
          if not exists (select 1 from pg_roles where rolname = 'relay_app') then
            create role relay_app nologin nosuperuser nobypassrls;
          end if;
        end $$
    """)
    op.execute("grant relay_app to current_user")
    op.execute("grant usage on schema public to relay_app")
    op.execute("grant select, insert, update, delete on all tables in schema public to relay_app")
    op.execute("grant usage, select on all sequences in schema public to relay_app")
    op.execute("alter default privileges in schema public grant select, insert, update, delete on tables to relay_app")
    op.execute("alter default privileges in schema public grant usage, select on sequences to relay_app")

    op.execute("""
        create or replace function relay_can_see(row_org uuid) returns boolean
        language sql stable as $$
          select coalesce(current_setting('app.system', true), '') = 'on'
              or row_org = nullif(current_setting('app.current_org', true), '')::uuid
        $$
    """)

    for table in ORG_TABLES:
        op.execute(f"alter table {table} enable row level security")
        op.execute(f"alter table {table} force row level security")
        op.execute(f"create policy org_isolation on {table} using (relay_can_see(org_id)) "
                   f"with check (relay_can_see(org_id))")

    # orgs and users have no org_id column of their own.
    op.execute("alter table orgs enable row level security")
    op.execute("alter table orgs force row level security")
    op.execute("create policy org_isolation on orgs using (relay_can_see(id)) with check (relay_can_see(id))")
    op.execute("alter table users enable row level security")
    op.execute("alter table users force row level security")
    op.execute("""
        create policy org_isolation on users using (
          coalesce(current_setting('app.system', true), '') = 'on'
          or exists (select 1 from memberships m where m.user_id = users.id and relay_can_see(m.org_id))
        ) with check (coalesce(current_setting('app.system', true), '') = 'on')
    """)

    # Supabase only: direct reads with a user's JWT (PostgREST / supabase-js) see only that user's orgs.
    op.execute(f"""
        do $$
        declare t text;
        begin
          if exists (select 1 from pg_namespace where nspname = 'auth')
             and exists (select 1 from pg_roles where rolname = 'authenticated') then
            create or replace function relay_user_orgs() returns setof uuid
              language sql stable security definer set search_path = public as
              'select org_id from memberships where user_id = auth.uid()';
            foreach t in array array[{", ".join(f"'{t}'" for t in ORG_TABLES)}] loop
              execute format('create policy member_read on %I for select to authenticated '
                             'using (org_id in (select relay_user_orgs()))', t);
            end loop;
            create policy member_read on orgs for select to authenticated using (id in (select relay_user_orgs()));
          end if;
        end $$
    """)


def downgrade() -> None:
    for table in (*ORG_TABLES, "orgs", "users"):
        op.execute(f"drop policy if exists org_isolation on {table}")
        op.execute(f"drop policy if exists member_read on {table}")
        op.execute(f"alter table {table} no force row level security")
        op.execute(f"alter table {table} disable row level security")
    op.execute("drop function if exists relay_user_orgs()")
    op.execute("drop function if exists relay_can_see(uuid)")
    op.execute("alter table bookings drop constraint if exists no_overlap")
