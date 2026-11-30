"""What the identity use cases need from the outside world, as interfaces.

`AuthService` depends on `AuthGateway`, never on MongoDB: the Mongo adapter in
`infrastructure/auth_gateway.py` implements it, and the tests hand the service
a stub instead (dependency inversion). The small frozen types here are what
crosses that boundary.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Protocol

from api.identity.domain.account import Profile

#: Every rejected sign-in says this, whatever was actually wrong with it. A
#: wrong password, an unknown address and an unknown username must be
#: indistinguishable, or the form becomes a way to discover who holds an
#: account at the school.
SIGN_IN_REFUSED = "Those credentials were not accepted."


@dataclass(frozen=True)
class AuthUser:
    id: uuid.UUID
    email: str


@dataclass(frozen=True)
class AuthSession:
    """A session handed back to the caller.

    The access token is the same JWT `api.identity.interface.security` verifies on every
    subsequent request; its claims are `sub`, `email` and `session_id`.
    """

    access_token: str
    refresh_token: str
    expires_in: int
    user: AuthUser


@dataclass(frozen=True)
class NewAccount:
    """Credentials for an account that is about to be created.

    Returned before the profile exists, so that the profile can be written in
    one piece with its own password hash. This is what replaced "create the
    auth user, then create its profile".
    """

    id: uuid.UUID
    password_hash: str


@dataclass(frozen=True)
class PendingUser:
    """A registration awaiting confirmation, and the two ways to confirm it.

    Both carry the same token: a code to type into the form the person is
    already looking at, and a link for the one who would rather click. The code
    leads in the email because the form is right there.
    """

    user: AuthUser
    action_link: str
    email_otp: str


class AuthGateway(Protocol):
    """Everything that touches a credential, so `AuthService` touches none."""

    def prepare_account(self, email: str, password: str) -> NewAccount: ...
    def issue_signup_code(self, profile: Profile) -> PendingUser: ...
    def verify_signup_code(self, email: str, code: str) -> AuthSession: ...
    def issue_recovery(self, profile: Profile) -> str: ...
    def complete_recovery(self, token: str, new_password: str) -> Profile: ...
    def find_user_by_email(self, email: str) -> AuthUser | None: ...
    def delete_user(self, user_id: uuid.UUID) -> None: ...
    def set_password(self, profile: Profile, password: str) -> None: ...
    def confirm(self, profile: Profile) -> Profile: ...
    def sign_in(self, email: str, password: str) -> AuthSession: ...
    def refresh(self, refresh_token: str) -> AuthSession: ...
    def sign_out(self, access_token: str) -> None: ...
