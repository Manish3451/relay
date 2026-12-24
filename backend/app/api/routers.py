"""Every router the app serves, in one list. Each part of the app adds its own line here.

Order matters only where paths overlap: a fixed path ("/v1/calls/ringing") must come before a path with a
parameter ("/v1/calls/{call_id}"), so the voice routers are listed before the calls router.
"""

from __future__ import annotations

from importlib import import_module

from fastapi import APIRouter

# "package.module" of each router module; each module exposes `router`.
ROUTER_MODULES: list[str] = [
]


def all_routers() -> list[APIRouter]:
    return [import_module(name).router for name in ROUTER_MODULES]
