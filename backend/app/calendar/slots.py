"""A slot id the agent can repeat back to us: resource + start + service, packed into one short string.

    SlotRef(resource, 2027-01-05T15:00Z, service) ──encode──► "c2xvdDp...": the model only copies it

It is NOT trusted: booking decodes it and checks everything again (the resource is ours and offers the service,
the time is inside opening hours and still free). A forged or stale id therefore fails safely.
"""

from __future__ import annotations

import base64
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from app.core.errors import AppError


@dataclass(frozen=True)
class SlotRef:
    resource_id: uuid.UUID
    starts_at: datetime
    service_id: uuid.UUID

    def encode(self) -> str:
        raw = f"{self.resource_id.hex}.{int(self.starts_at.timestamp())}.{self.service_id.hex}"
        return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")

    @staticmethod
    def decode(slot_id: str) -> SlotRef:
        try:
            padded = slot_id + "=" * (-len(slot_id) % 4)
            resource, ts, service = base64.urlsafe_b64decode(padded.encode()).decode().split(".")
            return SlotRef(uuid.UUID(hex=resource), datetime.fromtimestamp(int(ts), UTC), uuid.UUID(hex=service))
        except (ValueError, UnicodeDecodeError) as exc:
            raise AppError("invalid_slot", "That slot id is not one we offered.", status=422) from exc
