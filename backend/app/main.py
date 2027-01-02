"""The Relay web app: the JSON API, the call WebSockets, and the built React UI, in one FastAPI app.

    /api/health, /api/config     open
    /v1/...                      the dashboard + public API (login or API key; app/api/deps.py)
    /ws/call/{token}             a browser call (app/api/ws.py)
    /telephony/twilio/...        Twilio's webhook and media stream (off unless TELEPHONY_PROVIDER=twilio)
    everything else              the React app (static files, index.html for client-side routes)

Run: uv run uvicorn app.main:app --port 8030
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.routers import all_routers
from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import get_engine


def _show_app_logs() -> None:
    """Send our own log lines (loggers named app.*) at INFO and up to stdout, which Modal shows in its logs.
    Without a handler Python prints only warnings, so log.info(...) lines, like "prewake: speech GPU ready after
    92 s", were silently dropped. Only the app.* loggers: libraries (httpx, sqlalchemy) stay quiet."""
    app_log = logging.getLogger("app")
    if not app_log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
        app_log.addHandler(handler)
        app_log.setLevel(logging.INFO)


_show_app_logs()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    loop_task: asyncio.Task[None] | None = None
    if settings.scheduler_in_app:  # local convenience; production uses the Modal cron (modal_app.py)
        from app.scheduler.worker import run_forever

        loop_task = asyncio.create_task(run_forever(settings.scheduler_interval_s))
    yield
    if loop_task:
        loop_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await loop_task
    await get_engine().dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="Relay API", version="0.1.0", lifespan=lifespan,
                  docs_url="/api/docs", openapi_url="/api/openapi.json")
    if settings.environment != "production":
        app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5180"], allow_credentials=True,
                           allow_methods=["*"], allow_headers=["*"])

    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(exc.body(), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def _invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        fields = {".".join(str(p) for p in e["loc"][1:]) or "body": e["msg"] for e in exc.errors()}
        return JSONResponse({"error": {"code": "invalid", "message": "Some fields are not valid.", "fields": fields}},
                            status_code=422)

    for router in all_routers():
        app.include_router(router)

    _mount_ui(app)
    return app


def _mount_ui(app: FastAPI) -> None:
    """Serve the built React app. Unknown non-API paths get index.html so client-side routes survive a reload."""
    static = get_settings().static_dir
    index = static / "index.html"
    if not index.exists():
        return
    if (static / "assets").exists():
        app.mount("/assets", StaticFiles(directory=static / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def _spa(path: str) -> FileResponse:
        if path.startswith(("api/", "v1/", "ws/", "telephony/")):
            raise AppError("not_found", "no such endpoint", status=404)
        file = (static / path).resolve()
        if path and file.is_file() and static.resolve() in file.parents:
            return FileResponse(file)
        return FileResponse(index)


app = create_app()
