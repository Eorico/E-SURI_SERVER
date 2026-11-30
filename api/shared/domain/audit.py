"""The audit trail: an append-only record of the actions that change results.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import Field

from api.shared.domain.model import Doc, utcnow


class AuditLog(Doc):
    """Append-only trail for the actions that change results or release documents."""

    actor_id: uuid.UUID | None = None
    action: str
    entity_type: str
    entity_id: uuid.UUID | None = None
    metadata_json: dict | None = None
    ip_address: str | None = None
    created_at: datetime = Field(default_factory=utcnow)
    #: Microseconds since the epoch, and what the trail is actually ordered by.
    #:
    #: `created_at` is what a person reads; this is what sorts. A BSON datetime
    #: holds only milliseconds, so several entries written inside one
    #: millisecond - approving a section's papers in a loop - share a
    #: `created_at` and tie. MongoDB returns ties in no defined order, so the
    #: trail would read differently each time it was opened. An append-only
    #: trail has to read the same way twice, which is what this guarantees.
    sequence: int = Field(default_factory=lambda: int(utcnow().timestamp() * 1_000_000))
