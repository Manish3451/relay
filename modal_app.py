"""Relay on Modal: the web app (API + WebSockets + built React UI) and the scheduler, both on CPU.

    browser / Twilio ──► relay-app web (this file, sleeps when idle) ──► earshot-speech (GPU, already deployed)
                                 │                                   └► OpenRouter (only if LLM_PROVIDER=openrouter)
                                 └► Postgres (Supabase)  ◄── relay-app scheduler (every minute: due calls, retries)

Deploy (from the repo root; docs/DEPLOY.md has the full checklist):
    cd frontend && npm ci && npm run build && cd ..
    ~/.local/bin/modal run modal_app.py::migrate     # alembic upgrade head against DATABASE_URL
    ~/.local/bin/modal deploy modal_app.py
Secrets live in the Modal secret "relay-app" (DATABASE_URL, SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY,
SPEECH_TOKEN, and optional paid-provider keys), never in this file.
"""

from __future__ import annotations

import os
from pathlib import Path

import modal

HERE = Path(__file__).parent
DIST = HERE / "frontend" / "dist"
# The speech GPU service Earshot already runs (speech/modal_app.py there). Override with RELAY_SPEECH_URL.
SPEECH_URL = os.environ.get("RELAY_SPEECH_URL", "https://manishmandal192--earshot-speech-speech-web.us-east.modal.run")
IDLE_SECONDS = int(os.environ.get("RELAY_APP_IDLE_S", "300"))

app = modal.App("relay-app")
secret = modal.Secret.from_name("relay-app")

image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install("uv")
    .add_local_file(HERE / "backend" / "pyproject.toml", "/app/pyproject.toml", copy=True)
    .add_local_file(HERE / "backend" / "uv.lock", "/app/uv.lock", copy=True)
    .run_commands(
        "cd /app && uv export --frozen --no-dev --no-hashes --no-emit-project -o requirements.txt"
        " && uv pip install --system -r requirements.txt"
    )
    .env(
        {
            "ENVIRONMENT": "production",
            "AUTH_MODE": "supabase",
            "PUBLIC_BASE_URL": "https://manishmandal192--relay.us-east.modal.run",
            # "speech" = the earshot-speech GPU (paid minutes, only during a live call). RELAY_SPEECH_PROVIDER=fake
            # at deploy time turns it off (typed test calls, silent agent, no GPU).
            "STT_PROVIDER": os.environ.get("RELAY_SPEECH_PROVIDER", "speech"),
            "TTS_PROVIDER": os.environ.get("RELAY_SPEECH_PROVIDER", "speech"),
            "SPEECH_URL": SPEECH_URL,
            # The LLM brain (OpenRouter, PAID per reply) for agents whose Brain is "OpenRouter LLM"; switched on with
            # the owner's OK on 2027-01-01. LLM_API_KEY is in the relay-app secret. RELAY_LLM_PROVIDER=rules at
            # deploy time turns it off for everyone. The cap is per app container (it resets when one restarts), so
            # the OpenRouter key's own credit limit is the real ceiling.
            "LLM_PROVIDER": os.environ.get("RELAY_LLM_PROVIDER", "openrouter"),
            "LLM_MAX_COST_USD": "0.50",
            "SCHEDULER_IN_APP": "false",  # the cron function below runs the scheduler
            "PYTHONUNBUFFERED": "1",
        }
    )
    .add_local_file(HERE / "backend" / "alembic.ini", "/app/alembic.ini")
    .add_local_dir(HERE / "backend" / "migrations", "/app/migrations", ignore=["__pycache__"])
    .add_local_dir(HERE / "backend" / "models", "/app/models")
    .add_local_dir(HERE / "backend" / "eval", "/app/eval", ignore=["__pycache__", "results"])
    .add_local_dir(HERE / "backend" / "app", "/app/app", ignore=["__pycache__"])
    .add_local_dir(DIST, "/app/static")
)


def _enter_app() -> None:
    import sys

    sys.path.insert(0, "/app")
    os.chdir("/app")
    os.environ["STATIC_DIR"] = "/app/static"


@app.function(
    image=image,
    secrets=[secret],
    cpu=1.0,
    memory=1024,
    scaledown_window=IDLE_SECONDS,
    min_containers=0,
    max_containers=1,  # the live-call hub (SSE) is in memory: one copy sees every call
    timeout=3600,  # a live call is one long WebSocket
)
@modal.concurrent(max_inputs=50)
@modal.asgi_app(label="relay")
def web():
    _enter_app()
    from app.main import app as fastapi_app

    return fastapi_app


@app.function(image=image, secrets=[secret], cpu=0.25, memory=512, timeout=120, schedule=modal.Period(minutes=1))
def scheduler_tick() -> dict:
    """One scheduler pass: expand rules, dial due calls (after the compliance guard), retries, webhooks."""
    _enter_app()
    import asyncio
    from dataclasses import asdict

    from app.scheduler.worker import run_tick

    return asdict(asyncio.run(run_tick()))


@app.function(image=image, secrets=[secret], timeout=600)
def migrate() -> None:
    """alembic upgrade head against the DATABASE_URL in the relay-app secret."""
    _enter_app()
    import subprocess

    subprocess.run(["alembic", "upgrade", "head"], cwd="/app", check=True)
