"""Correlation id, access logging and response timing."""

from __future__ import annotations

import time
import uuid
from typing import Any

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from api.shared.infrastructure.logging import (
    USER_NAME_SCOPE_KEY,
    USER_SCOPE_KEY,
    get_logger,
    request_id_var,
    user_id_var,
    user_name_var,
)

logger = get_logger("api.access")

#: Accept an inbound id only if it looks like one we would have generated.
_MAX_INBOUND_ID = 64


def client_address(scope: Scope) -> str:
    """`host:port`, as the access line prints it.

    The port is part of it because two requests from one host are otherwise
    indistinguishable in the log. A request with no client - an internal call,
    or a test transport - prints a dash rather than crashing the log line it
    was supposed to describe.
    """
    client = scope.get("client")
    if not client:
        return "-"
    host, port = client
    return f"{host}:{port}"


class RequestContextMiddleware:
    """Gives every request an id, a caller, and one line saying what happened.

    Written as raw ASGI rather than on `BaseHTTPMiddleware`, and that is the
    whole reason the caller appears on the access line at all.
    `BaseHTTPMiddleware` runs the rest of the application in a *separate task*,
    so a context variable set downstream - `user_id_var`, in the dependency
    that verifies the token - is set in a copied context and is gone again by
    the time the middleware resumes. Every access line said `anon`, including
    the authenticated ones.

    Raw ASGI calls the next app in this same context, so what the auth
    dependency sets is still there when the line is written.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # Websockets and lifespan have no access line to write.
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = self._request_id(scope)
        token = request_id_var.set(request_id)
        # Starts empty and is filled once a token has been verified, so an
        # unauthenticated request logs as anonymous rather than inheriting
        # whoever was served last on this worker.
        user_token = user_id_var.set(None)
        name_token = user_name_var.set(None)

        client = client_address(scope)
        http_version = scope.get("http_version", "1.1")
        method = scope.get("method", "-")
        path = scope.get("path", "-")
        started = time.perf_counter()
        status: int | None = None

        async def send_with_request_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        try:
            try:
                await self.app(scope, receive, send_with_request_id)
            except Exception:
                # The exception handlers build the body; just record the attempt.
                logger.exception(
                    "request_failed",
                    extra=self._fields(
                        scope, method, path, client, http_version, started, status=None
                    ),
                )
                raise

            logger.info(
                "request",
                extra=self._fields(
                    scope, method, path, client, http_version, started, status
                ),
            )
        finally:
            request_id_var.reset(token)
            user_id_var.reset(user_token)
            user_name_var.reset(name_token)

    @staticmethod
    def _request_id(scope: Scope) -> str:
        """Reuse an inbound id when it is plausible, else mint one.

        Accepting a caller's id lets a trace span the frontend and this API.
        It is bounded and checked for printability first: it is echoed back in
        a header and written to the log, and neither should carry whatever a
        client felt like sending.
        """
        for key, value in scope.get("headers", []):
            if key == b"x-request-id":
                incoming = value.decode("latin-1", "replace")
                if 0 < len(incoming) <= _MAX_INBOUND_ID and incoming.isprintable():
                    return incoming
                break
        return uuid.uuid4().hex

    @staticmethod
    def _fields(
        scope: Scope,
        method: str,
        path: str,
        client: str,
        http_version: str,
        started: float,
        status: int | None,
    ) -> dict[str, Any]:
        fields: dict[str, Any] = {
            "method": method,
            "path": path,
            "client": client,
            "http_version": http_version,
            # The scope first: a value set in the endpoint survives in it,
            # where a context variable does not get back past the middlewares
            # that run the endpoint in their own task. The variable is the
            # fallback for anything logged without a scope.
            "user_id": scope.get(USER_SCOPE_KEY) or user_id_var.get(),
            "user_name": scope.get(USER_NAME_SCOPE_KEY) or user_name_var.get(),
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        }
        if status is not None:
            fields["status"] = status
        return fields
