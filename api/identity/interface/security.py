"""Authentication and authorisation.

This server issues the JWT (`api.identity.infrastructure.tokens`); this module verifies it and
resolves the caller's profile.

`RoleChecker` is a callable dependency, so a route declares the roles it needs
declaratively and no controller hand-rolls a role test (DRY, and new roles need
no change here — OCP).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pymongo.database import Database

from api.identity.domain.account import Profile
from api.identity.domain.permissions import Permission, describe, permissions_for
from api.identity.domain.roles import AdminType, UserRole
from api.identity.infrastructure.profile_repository import ProfileRepository
from api.identity.infrastructure.tokens import decode_access_token
from api.shared.domain.errors import AuthenticationError, PermissionDeniedError
from api.shared.infrastructure.config import settings
from api.shared.infrastructure.logging import (
    USER_NAME_SCOPE_KEY,
    USER_SCOPE_KEY,
    get_logger,
    user_id_var,
    user_name_var,
)
from api.shared.infrastructure.mongo import get_db

logger = get_logger(__name__)

bearer_scheme = HTTPBearer(auto_error=False, description="E-SURI access token")


@dataclass(frozen=True)
class CurrentUser:
    """The verified identity from the token — no database access involved."""

    id: uuid.UUID
    email: str | None
    session_id: str | None


@dataclass(frozen=True)
class Principal:
    """A verified user together with the profile row that carries their role."""

    user: CurrentUser
    profile: Profile

    @property
    def id(self) -> uuid.UUID:
        return self.user.id

    @property
    def role(self) -> UserRole:
        return self.profile.role

    @property
    def school_id(self) -> uuid.UUID | None:
        return self.profile.school_id

    @property
    def learning_area_id(self) -> uuid.UUID | None:
        return self.profile.learning_area_id

    @property
    def admin_type(self) -> AdminType | None:
        """Which kind of administrator, or None for every other role."""
        return self.profile.admin_type

    @property
    def department_id(self) -> uuid.UUID | None:
        """The department a master teacher oversees; None for everyone else."""
        return self.profile.department_id

    def is_admin_type(self, *types: AdminType) -> bool:
        return self.role is UserRole.administrator and self.admin_type in types

    @property
    def permissions(self) -> frozenset[Permission]:
        """Everything this caller may do, derived from the grant table.

        Computed rather than stored: the rules live in one place, so a change
        there takes effect for every signed-in account on their next request
        instead of needing anything re-issued.
        """
        return permissions_for(self.role, self.admin_type)

    def can(self, *permissions: Permission) -> bool:
        """Whether the caller holds all of these."""
        held = self.permissions
        return all(permission in held for permission in permissions)

    @property
    def sees_whole_school(self) -> bool:
        """True for the two administrator types whose reports are school-wide.

        A master teacher is deliberately excluded: their analytics are their
        department's, which is the point of the filter.
        """
        return self.is_admin_type(AdminType.assessment_coordinator, AdminType.school_head)

    def is_at_least(self, role: UserRole) -> bool:
        return _RANK[self.role] >= _RANK[role]


#: Privilege ordering, used by `is_at_least` for "coordinator or above" checks.
_RANK: dict[UserRole, int] = {
    UserRole.subject_teacher: 0,
    UserRole.subject_coordinator: 1,
    UserRole.administrator: 2,
}


def remember_user(
    request: Request, user_id: uuid.UUID | str, username: str | None = None
) -> None:
    """Record who this request turned out to be.

    Written in both places on purpose: the context variable is what puts the
    caller on the detail lines logged inside the endpoint, and the scope is
    what carries it back out to the access line past the middlewares that run
    the endpoint in their own task.

    `username` is optional because the token is decoded before the profile is
    read: the first call knows only the id, and the one that loads the profile
    fills in the name. Logging prefers the name when it has one.
    """
    value = str(user_id)
    user_id_var.set(value)
    request.scope[USER_SCOPE_KEY] = value
    if username:
        user_name_var.set(username)
        request.scope[USER_NAME_SCOPE_KEY] = username


def decode_token(token: str) -> dict:
    """Verify signature, audience and expiry. Raises on anything unexpected.

    Kept as a thin alias over `api.identity.infrastructure.tokens.decode_access_token`: the tests
    and the scripts call it by this name, and the verification rules belong
    beside the code that issues the tokens rather than being stated twice.
    """
    return decode_access_token(token)


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> CurrentUser:
    if credentials is None or not credentials.credentials:
        raise AuthenticationError("Sign in to continue.")

    claims = decode_token(credentials.credentials)
    try:
        user_id = uuid.UUID(str(claims["sub"]))
    except (KeyError, ValueError) as exc:
        raise AuthenticationError("Invalid authentication token.") from exc

    remember_user(request, user_id)
    return CurrentUser(
        id=user_id,
        email=claims.get("email"),
        session_id=claims.get("session_id"),
    )


def get_principal(
    request: Request,
    user: CurrentUser = Depends(get_current_user),
    db: Database = Depends(get_db),
) -> Principal:
    # One read: the role details are embedded, so there is nothing to join.
    profile = ProfileRepository(db).with_role_details(user.id)
    if profile is None:
        raise PermissionDeniedError("This account has no profile yet. Contact your administrator.")
    if not profile.is_active:
        raise PermissionDeniedError("This account has been deactivated.")
    # This is the first point in a request where the name behind the token is
    # known, so it is where the log line stops saying `ec91c88c` and starts
    # saying `Admin_Eorico` - the same thing the person's address bar shows.
    remember_user(request, profile.id, profile.username)
    return Principal(user=user, profile=profile)


class RoleChecker:
    """Dependency enforcing that the caller holds one of the allowed roles."""

    def __init__(self, *allowed: UserRole):
        self.allowed = frozenset(allowed)

    def __call__(self, principal: Principal = Depends(get_principal)) -> Principal:
        if self.allowed and principal.role not in self.allowed:
            raise PermissionDeniedError("Your role does not allow this action.")
        return principal


#: Any signed-in, active account. Used where the route is about the caller
#: themselves - their own profile - and there is no capability to check.
require_user = RoleChecker()

#: Kept for the few places that genuinely mean "an administrator of some kind",
#: regardless of which. Anything that means a *capability* uses `Requires`
#: instead: `require_admin` could not tell a school head from an assessment
#: coordinator, which is how the school head ended up with the template
#: manager and the role assigner.
require_admin = RoleChecker(UserRole.administrator)


class Requires:
    """Dependency enforcing that the caller holds every listed permission.

    Routes declare the capability they need rather than the role that happens
    to have it, so moving a capability between account types is an edit to the
    grant table and nothing else.

    The refusal names what is missing in the user's terms - "only the
    assessment coordinator can open or close a term" - because a bare
    "forbidden" leaves someone with nothing to do next.
    """

    def __init__(self, *permissions: Permission):
        if not permissions:
            raise ValueError("Requires() needs at least one permission")
        self.permissions = permissions

    def __call__(self, principal: Principal = Depends(get_principal)) -> Principal:
        for permission in self.permissions:
            if permission not in principal.permissions:
                logger.info(
                    "permission_denied",
                    extra={
                        "permission": permission.value,
                        "role": principal.role.value,
                        "admin_type": principal.admin_type.value
                        if principal.admin_type
                        else None,
                    },
                )
                raise PermissionDeniedError(describe(permission))
        return principal


class AdminTypeChecker:
    """Narrows `administrator` to particular kinds of administrator.

    All three types hold the same role, so the role check alone cannot tell
    them apart - a school head reads reports but does not open a term, and a
    master teacher sees one department rather than the school.
    """

    def __init__(self, *allowed: AdminType, reason: str):
        self.allowed = frozenset(allowed)
        self.reason = reason

    def __call__(self, principal: Principal = Depends(require_admin)) -> Principal:
        if principal.admin_type not in self.allowed:
            raise PermissionDeniedError(self.reason)
        return principal


#: Opening and closing a cycle, and releasing certificates, belong to the one
#: person who runs the assessment calendar.
require_assessment_coordinator = AdminTypeChecker(
    AdminType.assessment_coordinator,
    reason="Only the assessment coordinator can do this.",
)

#: Reading the whole school's reports: the coordinator and the school head.
#: A master teacher reads their department through the department filter.
require_school_wide_reader = AdminTypeChecker(
    AdminType.assessment_coordinator,
    AdminType.school_head,
    reason="This report covers the whole school; your account is scoped to a department.",
)


def client_ip(request: Request) -> str:
    """Best-effort client address.

    `X-Forwarded-For` is only trusted when the app sits behind a proxy we
    configured; otherwise a caller could spoof it to dodge rate limits.
    """
    if settings.is_production:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"
