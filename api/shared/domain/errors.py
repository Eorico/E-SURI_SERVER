"""Errors the domain raises.

Each names a kind of failure, not an HTTP status. Nothing here knows it is
behind a web API; the interface layer (`error_handlers.STATUS`) decides how each
kind is answered, so a script or a test can raise and catch these without
FastAPI in the picture.
"""

from __future__ import annotations


class DomainError(Exception):
    """Base class for every expected, business-level failure.

    `code` is the stable, machine-readable name the client switches on; the
    message is for people.
    """

    code: str = "domain_error"

    def __init__(self, message: str, *, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class NotFoundError(DomainError):
    code = "not_found"


class ConflictError(DomainError):
    code = "conflict"


class ValidationError(DomainError):
    code = "validation_error"


class PermissionDeniedError(DomainError):
    code = "forbidden"


class AuthenticationError(DomainError):
    code = "unauthenticated"


class RateLimitedError(DomainError):
    code = "rate_limited"

    def __init__(self, message: str, *, retry_after: int):
        super().__init__(message, details={"retry_after": retry_after})
        self.retry_after = retry_after


class UpstreamError(DomainError):
    """The database, storage or another dependency failed."""

    code = "upstream_error"
