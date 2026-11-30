"""The MongoDB implementation of `AuthGateway`: credentials, sessions and codes.

Everything that touches a password hash, a token or a mailed code is here, so
`AuthService` decides and this carries the decision out.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from logging import INFO, WARNING

from api.identity.application.ports import (
    SIGN_IN_REFUSED,
    AuthSession,
    AuthUser,
    NewAccount,
    PendingUser,
)
from api.identity.domain.account import Profile
from api.identity.domain.session import PURPOSE_RESET, PURPOSE_SIGNUP, Session
from api.identity.infrastructure import tokens
from api.identity.infrastructure.passwords import (
    hash_password,
    needs_rehash,
    verify_password,
    waste_a_verification,
)
from api.identity.infrastructure.profile_repository import ProfileRepository
from api.identity.infrastructure.session_repository import EmailTokenRepository, SessionRepository
from api.shared.domain.errors import AuthenticationError, ValidationError
from api.shared.infrastructure.config import settings
from api.shared.infrastructure.logging import get_logger

logger = get_logger(__name__)


class MongoAuthGateway:
    """Issues and checks credentials against MongoDB.

    Holds its own repositories rather than borrowing the service's, so the
    service can be handed a stub gateway and tested with no database at all -
    which is how `tests/test_auth_routes.py` runs.
    """

    def __init__(
        self,
        profiles: ProfileRepository,
        sessions: SessionRepository,
        email_tokens: EmailTokenRepository,
    ):
        self.profiles = profiles
        self.sessions = sessions
        self.email_tokens = email_tokens

    # --- account creation -------------------------------------------------
    def prepare_account(self, email: str, password: str) -> NewAccount:
        """An id and a password hash for an account not yet written.

        No I/O: the caller inserts the profile, so there is no half-made
        account to clean up if that insert fails.
        """
        return NewAccount(id=uuid.uuid4(), password_hash=hash_password(password))

    def issue_signup_code(self, profile: Profile) -> PendingUser:
        """Mint and record a confirmation code for an existing profile."""
        if not profile.email:
            raise ValidationError("That account has no email address to confirm.")

        code = tokens.new_code()
        self.email_tokens.issue_signup(
            user_id=profile.id,
            email=profile.email,
            code=code,
            expires_at=tokens.signup_code_expiry(),
        )
        link = f"{settings.PUBLIC_APP_URL}/verify-code?email={profile.email}&code={code}"
        return PendingUser(
            user=AuthUser(id=profile.id, email=profile.email),
            action_link=link,
            email_otp=code,
        )

    def verify_signup_code(self, email: str, code: str) -> AuthSession:
        """Confirm an address and sign the person in, in one step.

        Every failure reads the same to the caller. Saying "that code expired"
        rather than "wrong code" would confirm the address is registered.
        """
        profile = self.profiles.by_email(email)
        if profile is None:
            logger.info("signup_verify_unknown_address")
            raise AuthenticationError("That code was not accepted.")

        token = self.email_tokens.newest_for(profile.id, PURPOSE_SIGNUP)
        if token is None or not token.is_live:
            raise AuthenticationError("That code has expired. Ask for a new one.")

        if not tokens.matches(code, token.code_hash):
            self.email_tokens.record_failure(token)
            raise AuthenticationError("That code was not accepted.")

        self.email_tokens.consume(token)
        self.confirm(profile)
        return self._open_session(profile)

    def confirm(self, profile: Profile) -> Profile:
        """Mark the address proven. Idempotent."""
        profile.confirm_email()
        return self.profiles.save(profile)

    def find_user_by_email(self, email: str) -> AuthUser | None:
        profile = self.profiles.by_email(email)
        if profile is None or not profile.email:
            return None
        return AuthUser(id=profile.id, email=profile.email)

    def delete_user(self, user_id: uuid.UUID) -> None:
        """Remove an account and everything that could still authenticate it.

        The sessions and tokens go too. A profile deleted on its own would
        leave a live refresh token pointing at nothing - the mirror image of
        the orphaned auth user this migration got rid of.
        """
        self.sessions.delete_where(user_id=user_id)
        self.email_tokens.delete_where(user_id=user_id)
        profile = self.profiles.get(user_id)
        if profile is not None:
            self.profiles.delete(profile)

    # --- credentials ------------------------------------------------------
    def set_password(self, profile: Profile, password: str) -> None:
        """Replace the password and end every session it could still open.

        Changing a password has to take away the access someone already has:
        a refresh token issued under the old password would otherwise keep
        working for a fortnight.
        """
        profile.change_password(hash_password(password))
        self.profiles.save(profile)
        revoked = self.sessions.revoke_all_for(profile.id)
        logger.info(
            "password_changed",
            extra={"user_id": str(profile.id), "sessions_revoked": revoked},
        )

    def sign_in(self, email: str, password: str) -> AuthSession:
        profile = self.profiles.by_email(email)
        if profile is None:
            # Spend the time a real check would take before refusing. The
            # messages are identical by design, and this is what stops a
            # stopwatch telling the two apart anyway.
            waste_a_verification()
            logger.info("sign_in_unknown_address")
            raise AuthenticationError(SIGN_IN_REFUSED)

        if profile.is_locked:
            # Refused with the same words as everything else: "this account is
            # locked" would confirm the account exists, which is the thing the
            # wording exists to avoid.
            waste_a_verification()
            logger.warning(
                "sign_in_while_locked",
                extra={"user_id": str(profile.id), "until": profile.locked_until.isoformat()},
            )
            raise AuthenticationError(SIGN_IN_REFUSED)

        if not verify_password(password, profile.password_hash):
            self._count_failure(profile)
            raise AuthenticationError(SIGN_IN_REFUSED)

        if profile.email_confirmed_at is None:
            # A distinct message, and deliberately so: the password was right,
            # so this tells the owner of the account something they need to
            # know and tells an attacker nothing they did not already prove.
            raise AuthenticationError(
                "Confirm your email address first - check your inbox for the code."
            )

        # The one moment the plaintext is in hand, so the one moment the hash
        # can be rebuilt if the cost settings have since been raised.
        if needs_rehash(profile.password_hash or ""):
            profile.password_hash = hash_password(password)
        profile.record_sign_in()
        self.profiles.save(profile)
        return self._open_session(profile)

    def _count_failure(self, profile: Profile) -> None:
        """Record a wrong password, and lock the account past the threshold."""
        locked = profile.record_failed_sign_in(
            lock_after=settings.MAX_FAILED_SIGN_INS,
            lock_for=timedelta(seconds=settings.SIGN_IN_LOCKOUT_SECONDS),
        )
        self.profiles.save(profile)
        logger.log(
            WARNING if locked else INFO,
            "sign_in_account_locked" if locked else "sign_in_wrong_password",
            extra={"user_id": str(profile.id), "attempts": profile.failed_sign_ins},
        )

    def refresh(self, refresh_token: str) -> AuthSession:
        """Renew a session, replacing the refresh token as it goes.

        The old token is revoked and a new one issued. Rotation means a stolen
        refresh token is good for one use at most, and the legitimate client's
        next attempt fails loudly instead of the two sharing a session
        indefinitely.
        """
        session = self.sessions.by_token(tokens.digest(refresh_token))
        if session is None or not session.is_live:
            raise AuthenticationError("Your session has expired. Sign in again.")

        profile = self.profiles.get(session.user_id)
        if profile is None or not profile.is_active:
            self.sessions.revoke(session)
            raise AuthenticationError("Your session has expired. Sign in again.")

        self.sessions.revoke(session)
        return self._open_session(profile)

    def sign_out(self, access_token: str) -> None:
        """End the session the token names. Never raises.

        Signing out must not fail: a caller who is told it did not work has no
        way to try harder, and the honest outcome of "this token is unusable"
        is the one they wanted anyway.
        """
        session_id = tokens.session_id_of(access_token)
        if session_id is None:
            logger.info("sign_out_unreadable_token")
            return
        self.sessions.revoke_by_id(session_id)

    # --- password recovery ------------------------------------------------
    def issue_recovery(self, profile: Profile) -> str:
        """Record a reset token and return the link that carries it."""
        if not profile.email:
            raise ValidationError("That account has no email address.")

        token = tokens.new_reset_token()
        self.email_tokens.issue_reset(
            user_id=profile.id,
            email=profile.email,
            token=token,
            expires_at=tokens.password_reset_expiry(),
        )
        return f"{settings.PUBLIC_APP_URL}/reset-password?token={token}"

    def complete_recovery(self, token: str, new_password: str) -> Profile:
        """Set a new password against a reset token, spending the token."""
        record = self.email_tokens.by_token_hash(tokens.digest(token), PURPOSE_RESET)
        if record is None or not record.is_live:
            raise AuthenticationError(
                "That reset link has expired. Ask for a new one."
            )

        profile = self.profiles.get(record.user_id)
        if profile is None:
            raise AuthenticationError("That reset link is no longer valid.")

        self.email_tokens.consume(record)
        self.set_password(profile, new_password)
        # Someone who can prove they read the mailbox has proven the address,
        # which is the same thing the signup code proves.
        return self.confirm(profile)

    # --- helpers ----------------------------------------------------------
    def _open_session(self, profile: Profile) -> AuthSession:
        """Record a refresh token and mint the access token beside it."""
        refresh_token = tokens.new_refresh_token()
        session = self.sessions.add(
            Session(
                user_id=profile.id,
                token_hash=tokens.digest(refresh_token),
                expires_at=tokens.refresh_expiry(),
            )
        )
        access_token, expires_in = tokens.issue_access_token(
            user_id=profile.id, email=profile.email, session_id=session.id
        )
        return AuthSession(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=expires_in,
            user=AuthUser(id=profile.id, email=profile.email or ""),
        )
