"""How domain errors and database failures become HTTP responses.

One response shape for every error, so the client has a single thing to parse.
"""

from __future__ import annotations

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pymongo.errors import (
    DuplicateKeyError,
    ExecutionTimeout,
    PyMongoError,
    ServerSelectionTimeoutError,
)

from api.shared.domain.errors import (
    AuthenticationError,
    ConflictError,
    DomainError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitedError,
    UpstreamError,
    ValidationError,
)
from api.shared.infrastructure.logging import get_logger, request_id_var

#: Starlette renamed this constant; pin the number so both versions work.
HTTP_422_UNPROCESSABLE = 422

#: How each kind of domain failure is answered. Looked up along the class's
#: ancestry, so a new error subclassing one of these is answered like its parent
#: without being listed (open for extension, closed for modification).
STATUS: dict[type[DomainError], int] = {
    DomainError: status.HTTP_400_BAD_REQUEST,
    NotFoundError: status.HTTP_404_NOT_FOUND,
    ConflictError: status.HTTP_409_CONFLICT,
    ValidationError: HTTP_422_UNPROCESSABLE,
    PermissionDeniedError: status.HTTP_403_FORBIDDEN,
    AuthenticationError: status.HTTP_401_UNAUTHORIZED,
    RateLimitedError: status.HTTP_429_TOO_MANY_REQUESTS,
    UpstreamError: status.HTTP_502_BAD_GATEWAY,
}


def status_for(error: DomainError) -> int:
    """The HTTP status for a domain error: its own class's, or its nearest parent's."""
    return next(STATUS[kind] for kind in type(error).__mro__ if kind in STATUS)


logger = get_logger(__name__)


def _body(code: str, message: str, details: dict | None = None) -> dict:
    payload: dict = {"error": {"code": code, "message": message}}
    if details:
        payload["error"]["details"] = details
    if (rid := request_id_var.get()) is not None:
        payload["error"]["request_id"] = rid
    return payload


def _reply(status_code: int, code: str, message: str, details: dict | None = None) -> JSONResponse:
    return JSONResponse(status_code=status_code, content=_body(code, message, details))


def register_exception_handlers(app: FastAPI) -> None:
    """Attach one handler per failure class. Called by the app factory."""

    @app.exception_handler(DomainError)
    async def _domain(_: Request, exc: DomainError) -> JSONResponse:
        headers = {"Retry-After": str(exc.retry_after)} if isinstance(exc, RateLimitedError) else None
        return JSONResponse(
            status_code=status_for(exc),
            content=_body(exc.code, exc.message, exc.details),
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Pydantic's raw errors can echo submitted values; send only the location
        # and reason so a rejected payload never comes back in the response.
        safe = [
            {"field": ".".join(str(p) for p in err.get("loc", ())), "reason": err.get("msg", "")}
            for err in exc.errors()
        ]
        return _reply(
            HTTP_422_UNPROCESSABLE,
            "validation_error",
            "The request body failed validation.",
            {"fields": safe},
        )

    @app.exception_handler(DuplicateKeyError)
    async def _duplicate(_: Request, exc: DuplicateKeyError) -> JSONResponse:
        """A unique index refused the write.

        What `IntegrityError` used to catch. The message stays generic on
        purpose: the index name would say which field collided, and on the
        registration form that is how you discover which email addresses and
        usernames are already taken.
        """
        logger.warning("duplicate_key", extra={"detail": str(exc.details)})
        return _reply(
            status.HTTP_409_CONFLICT,
            "conflict",
            "That record conflicts with one that already exists.",
        )

    @app.exception_handler(ServerSelectionTimeoutError)
    async def _unreachable(_: Request, exc: ServerSelectionTimeoutError) -> JSONResponse:
        """No cluster member could be reached inside the timeout.

        Separated from the general driver error because it is the one a
        deployment actually hits - a wrong URI, an IP that is not on the Atlas
        access list, or a cluster that has been paused - and it should read as
        "not reachable" rather than as a fault in the request.
        """
        logger.error("mongo_unreachable", extra={"detail": str(exc)})
        return _reply(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "database_unavailable",
            "The database is not reachable right now.",
        )

    @app.exception_handler(ExecutionTimeout)
    async def _too_slow(_: Request, exc: ExecutionTimeout) -> JSONResponse:
        """An operation outran its time limit - the old statement_timeout."""
        logger.warning("mongo_timeout", extra={"detail": str(exc)})
        return _reply(
            status.HTTP_504_GATEWAY_TIMEOUT,
            "database_timeout",
            "That took too long. Narrow it and try again.",
        )

    @app.exception_handler(PyMongoError)
    async def _database(_: Request, exc: PyMongoError) -> JSONResponse:
        logger.exception("database_error", exc_info=exc)
        return _reply(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "database_unavailable",
            "The database is not reachable right now.",
        )

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        # Never leak a traceback or driver message to the client.
        logger.exception("unhandled_error", exc_info=exc)
        return _reply(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "internal_error",
            "Something went wrong on our end.",
        )
