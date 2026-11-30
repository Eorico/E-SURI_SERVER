"""The state that proves who someone is between requests: live refresh tokens and mailed codes.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import Field

from api.shared.domain.model import Doc, utcnow


class Session(Doc):
    """One issued refresh token.

    Recorded rather than left stateless so that signing out actually ends the
    session. A stateless refresh token cannot be withdrawn: it stays valid
    until it lapses, which would have quietly weakened `POST /auth/logout`
    from "this session is over" to "please stop using it".

    `expires_at` carries a TTL index, so MongoDB deletes lapsed sessions
    without a cron job.
    """

    user_id: uuid.UUID
    #: SHA-256 of the token, not the token. A leaked database then yields
    #: nothing usable, the same reason passwords are hashed.
    token_hash: str
    issued_at: datetime = Field(default_factory=utcnow)
    expires_at: datetime
    revoked_at: datetime | None = None
    user_agent: str | None = None
    ip_address: str | None = None

    @property
    def is_live(self) -> bool:
        return self.revoked_at is None and self.expires_at > utcnow()


#: `EmailToken.purpose`. Constants rather than an enum: they never reach a
#: response or a form, so there is nothing for an enum to validate at the edge.
PURPOSE_SIGNUP = "signup"


PURPOSE_RESET = "password_reset"


class EmailToken(Doc):
    """A registration code or a password-reset token.

    One collection for both because they differ only in `purpose` and lifetime;
    two would have meant the same expiry, attempt-counting and single-use logic
    written twice.

    `attempts` is what stops a six-digit code being guessed: the code is short
    enough to brute force at a million tries, so the token is spent after a few
    wrong ones and a fresh one must be requested.
    """

    user_id: uuid.UUID
    email: str
    purpose: str
    #: SHA-256 of the code, for the same reason as `Session.token_hash`.
    code_hash: str
    expires_at: datetime
    consumed_at: datetime | None = None
    attempts: int = 0
    created_at: datetime = Field(default_factory=utcnow)

    @property
    def is_live(self) -> bool:
        return self.consumed_at is None and self.expires_at > utcnow()
