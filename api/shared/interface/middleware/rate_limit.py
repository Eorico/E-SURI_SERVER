"""Per-client rate limiting on a five-minute window.

The tier is chosen from the path and method, so a new route inherits a sensible
limit without being registered anywhere (OCP). Authenticated callers are keyed
by user id; everyone else by client address, which stops one signed-in account
from being throttled by someone else behind the same NAT.
"""

from __future__ import annotations

import jwt
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from api.identity.interface.security import client_ip
from api.shared.infrastructure.config import settings
from api.shared.infrastructure.rate_limit import RateLimitTier, limiter

#: Paths that must stay reachable for health checks and docs.
#: Paths that are never metered. Interactive docs, and the liveness probe -
#: which answers from memory and touches nothing.
EXEMPT_PREFIXES = ("/docs", "/redoc", "/openapi.json")
EXEMPT_PATHS = ("/api/v1/health",)


def is_exempt(path: str) -> bool:
    """Whether a path bypasses the limiter entirely.

    Liveness is matched exactly rather than by prefix, deliberately. Readiness
    lives under the same prefix and pings the cluster on every call, so
    exempting the prefix would leave an unauthenticated endpoint that anyone
    could use to make the database do work - a load amplifier pointed at the
    one thing in the system that is hardest to scale. It is metered on the READ
    tier instead, which is three hundred calls per five minutes: far more than
    any load balancer needs and far less than a flood.
    """
    return path in EXEMPT_PATHS or path.startswith(EXEMPT_PREFIXES)


#: Renewing or ending a session is not a credential attempt.
SESSION_SUFFIXES = ("/auth/refresh", "/auth/logout")

#: Routes that live under /auth but take and hand out no secret: public
#: reference data for the sign-up form, your own profile, the staff list, a
#: role assignment. These are ordinary reads and writes and are metered as
#: such.
#:
#: Naming them is the point. The rule used to be `"/auth/" in path`, which also
#: caught `GET /auth/signup-options` - fetched by the sign-up page before
#: anyone has typed anything - and `GET /auth/me`, called by the route guard on
#: every navigation. Opening a page spent the credential budget, so a first,
#: correct sign-up was answered 429.
#:
#: This list is an exception to a rule that otherwise fails closed, so adding
#: to it is a decision about what is safe to meter loosely. Anything not named
#: here that writes under /auth gets the credential budget by default, which is
#: the right way round: a new credential endpoint should not have to remember
#: to opt in.
NON_CREDENTIAL_AUTH_PATHS = ("/auth/signup-options", "/auth/me", "/auth/users")

#: Methods that cannot change state, so cannot be a credential attempt.
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def _is_credential_attempt(path: str, method: str) -> bool:
    """Whether this request should be metered on the tight AUTH budget."""
    if "/auth/" not in path:
        return False
    if any(marker in path for marker in NON_CREDENTIAL_AUTH_PATHS):
        return False
    # A safe method under /auth that is not one of the named reads is still
    # only a read; nothing is submitted, so there is nothing to guess.
    return method.upper() not in SAFE_METHODS


def tier_for(request: Request) -> RateLimitTier:
    path = request.url.path.rstrip("/")
    if path.endswith(SESSION_SUFFIXES):
        return RateLimitTier.SESSION
    if _is_credential_attempt(path, request.method):
        return RateLimitTier.AUTH
    if "/scan" in path or path.endswith("/submissions/upload"):
        return RateLimitTier.SCAN
    if "/export" in path or "/download" in path or "/sheets" in path:
        return RateLimitTier.EXPORT
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        return RateLimitTier.WRITE
    return RateLimitTier.READ


def _caller_key(request: Request) -> str:
    """User id when we can read one cheaply, else the client address.

    The token is decoded without verification here — a forged id only ever
    costs the forger their own bucket, and real verification happens in the
    auth dependency.
    """
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        try:
            claims = jwt.decode(header[7:], options={"verify_signature": False})
            if subject := claims.get("sub"):
                return f"user:{subject}"
        except jwt.PyJWTError:
            pass
    return f"ip:{client_ip(request)}"


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if not settings.RATE_LIMIT_ENABLED or is_exempt(request.url.path):
            return await call_next(request)

        tier = tier_for(request)
        result = limiter.check(_caller_key(request), tier)

        if not result.allowed:
            return JSONResponse(
                status_code=429,
                content={
                    "error": {
                        "code": "rate_limited",
                        "message": "Too many requests. Try again shortly.",
                        "details": {"retry_after": result.retry_after},
                    }
                },
                headers={
                    "Retry-After": str(result.retry_after),
                    "X-RateLimit-Limit": str(result.limit),
                    "X-RateLimit-Remaining": "0",
                },
            )

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(result.limit)
        response.headers["X-RateLimit-Remaining"] = str(result.remaining)
        response.headers["X-RateLimit-Reset"] = str(result.reset_after)
        return response
