"""One error type for the whole app, so every failure reaches the browser in the same shape:

    raise AppError("slot_taken", "That time was just booked.", status=409)
    → HTTP 409  {"error": {"code": "slot_taken", "message": "That time was just booked."}}
"""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    def __init__(self, code: str, message: str, status: int = 400, fields: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.fields = fields

    def body(self) -> dict[str, Any]:
        err: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.fields:
            err["fields"] = self.fields
        return {"error": err}


def not_found(what: str) -> AppError:
    return AppError("not_found", f"{what} not found", status=404)
