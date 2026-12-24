"""Every router the app serves, in one list. Each part of the app adds its own line here.

Order matters only where paths overlap: a fixed path ("/v1/calls/ringing") must come before a path with a
parameter ("/v1/calls/{call_id}"), so the voice routers are listed before the calls router.
"""

from __future__ import annotations

from importlib import import_module

from fastapi import APIRouter

# "package.module" of each router module; each module exposes `router`.
ROUTER_MODULES: list[str] = [
    # core
    "app.api.v1.health",
    "app.api.v1.me",
    "app.api.v1.orgs",
    "app.api.v1.team",
    "app.api.v1.agents",
    "app.api.v1.kb",
    "app.api.v1.numbers",
    "app.api.v1.contacts",
    "app.api.v1.dnc",
    "app.api.v1.messages",
    "app.api.v1.analytics",
    "app.api.v1.integrations",
    "app.api.v1.webhooks",
    "app.api.v1.api_keys",
    # evals
    "app.api.v1.evals",
    # actions + scheduler
    "app.api.v1.calendar",
    "app.api.v1.services",
    "app.api.v1.resources",
    "app.api.v1.bookings",
    "app.api.v1.tools",
    "app.api.v1.scheduled_calls",
    "app.api.v1.call_rules",
    "app.api.v1.campaigns",
    "app.api.v1.outbound",
    "app.api.v1.compliance",
    "app.api.v1.scheduler",
    # voice: before calls (fixed /v1/calls/ringing paths)
    "app.api.v1.voice",
    "app.api.v1.live",
    "app.api.ws",
    "app.telephony.routes",
    # keep LAST: /v1/calls/{call_id} would swallow fixed paths like /v1/calls/ringing listed above it
    "app.api.v1.calls",
]


def all_routers() -> list[APIRouter]:
    return [import_module(name).router for name in ROUTER_MODULES]
