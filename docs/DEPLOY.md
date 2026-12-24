# Deploying Relay

```
 GitHub ──CI (ruff, pytest on Postgres, eval suite, lint, build, docker build)──► green
 laptop ──modal run modal_app.py::migrate──► Supabase Postgres   (alembic upgrade head)
 laptop ──modal deploy modal_app.py──► relay-app on Modal:
            web            https://<workspace>--relay.us-east.modal.run   (CPU, sleeps after 5 min idle)
            scheduler_tick every minute (CPU, 0.25 core)                    (due calls, retries, webhooks)
            speech         the already deployed earshot-speech GPU app (called only during a live call)
```

## Local (free)

```bash
docker run -d --name relay-pg -e POSTGRES_USER=relay -e POSTGRES_PASSWORD=relay -e POSTGRES_DB=relay \
  -p 55432:5432 pgvector/pgvector:pg16
cd backend && cp ../.env.example .env
uv sync && uv run alembic upgrade head && uv run python -m app.seed
uv run uvicorn app.main:app --port 8030          # API + UI (after `npm run build` in frontend/)
cd ../frontend && npm ci && npm run dev          # or the Vite dev server on http://localhost:5180
```

Tests: `cd backend && uv run pytest -q` (uses the `relay_test` database in the same container; create it once
with `docker exec relay-pg psql -U relay -c "create database relay_test"`).

## Production on Modal + Supabase (needs the owner's OK: Modal CPU is billed; Supabase free tier)

1. **Supabase project** (free tier): Authentication → enable Email (and Google if wanted); set Site URL to the
   Modal URL and add `<url>/app` and `<url>/reset-password` to the redirect URLs. Copy:
   - Project URL → `SUPABASE_URL`
   - Publishable (anon) key → `SUPABASE_PUBLISHABLE_KEY` (public by design)
   - Database → Connection string, **session pooler** (port 5432) or transaction pooler (6543), rewritten as
     `postgresql+psycopg://postgres.<ref>:<password>@<host>:<port>/postgres` → `DATABASE_URL`
2. **Modal secret** `relay-app` (Modal dashboard → Secrets, or the CLI):
   ```bash
   ~/.local/bin/modal secret create relay-app \
     DATABASE_URL='postgresql+psycopg://...' SUPABASE_URL='https://<ref>.supabase.co' \
     SUPABASE_PUBLISHABLE_KEY='sb_publishable_...' SPEECH_TOKEN='<same token earshot-speech expects>'
   ```
   Optional, only with an explicit OK because they cost money: `LLM_PROVIDER=openrouter` + `LLM_API_KEY`,
   `TELEPHONY_PROVIDER=twilio` + `TWILIO_*`, `DEEPGRAM_API_KEY`, `ELEVENLABS_API_KEY`, `SMS_PROVIDER=twilio`,
   `EMAIL_PROVIDER=resend` + `RESEND_API_KEY`.
3. **Build, migrate, deploy** (repo root):
   ```bash
   cd frontend && npm ci && npm run build && cd ..
   ~/.local/bin/modal run modal_app.py::migrate
   ~/.local/bin/modal deploy modal_app.py
   curl -sf https://<workspace>--relay.us-east.modal.run/api/health
   ```
4. Sign up on the URL; the first user creates an org in onboarding.

`PUBLIC_BASE_URL` in `modal_app.py` must match the real web URL (Twilio webhooks and WebSocket URLs use it).

## What costs money

| Thing | When | Default |
|---|---|---|
| Modal CPU (web) | while someone uses the app, + 5 min | on |
| Modal CPU (scheduler) | one short run per minute | on |
| earshot-speech GPU | only during a live call with `STT/TTS_PROVIDER=speech` | on in modal_app.py |
| OpenRouter, Twilio, Deepgram, ElevenLabs, Resend | only with their key **and** provider switched on | off |
