"""Sign-in, registration, password recovery and profile binding.

This server owns authentication outright: passwords, tokens, confirmation
codes and sessions are all issued and checked here, and the browser holds no
credential but this API's address.

A profile *is* an account, which is what makes registration a single document
insert - atomic, with no second system to fall out of step with and nothing to
compensate for if a write fails halfway.

The credential work sits behind `AuthGateway` so the service is testable
without a database (DIP), and `AuthService` reads as a sequence of decisions
rather than as a sequence of calls.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from api.identity.application.ports import SIGN_IN_REFUSED, AuthGateway, AuthSession
from api.identity.application.staff_service import RoleDetails
from api.identity.domain.account import Profile, Sex
from api.identity.domain.roles import AdminType, UserRole
from api.identity.infrastructure.passwords import waste_a_verification
from api.identity.infrastructure.profile_repository import (
    CoordinatorAssignmentRepository,
    ProfileRepository,
)
from api.school.infrastructure.school_repository import (
    DepartmentRepository,
    LearningAreaRepository,
    SchoolRepository,
)
from api.shared.domain.errors import (
    AuthenticationError,
    ConflictError,
    PermissionDeniedError,
    ValidationError,
)
from api.shared.infrastructure.logging import get_logger, user_id_var
from api.shared.infrastructure.mail import (
    Mailer,
    build_mailer,
    confirmation_message,
    password_reset_message,
)

logger = get_logger(__name__)


class AuthService:
    def __init__(
        self,
        gateway: AuthGateway,
        profiles: ProfileRepository,
        schools: SchoolRepository,
        learning_areas: LearningAreaRepository,
        assignments: CoordinatorAssignmentRepository,
        mailer: Mailer | None = None,
        departments: DepartmentRepository | None = None,
    ):
        self.gateway = gateway
        self.profiles = profiles
        self.schools = schools
        self.learning_areas = learning_areas
        self.assignments = assignments
        self.departments = departments
        self.role_details = RoleDetails(learning_areas, assignments, departments)
        self.mailer = mailer or build_mailer()

    def register(
        self,
        *,
        last_name: str,
        first_name: str,
        middle_initial: str | None,
        suffix: str | None,
        username: str,
        email: str,
        password: str,
        role: UserRole,
        school_id: uuid.UUID | None,
        learning_area_id: uuid.UUID | None,
        admin_type: AdminType | None = None,
        department_id: uuid.UUID | None = None,
        sex: Sex | None = None,
        require_confirmation: bool = True,
    ) -> Profile:
        """Create the account, then mail the code that activates it.

        The account is created with the role that was requested.
        """
        email = email.strip().lower()
        # Kept as typed. An address is a machine identifier and is folded; a
        # username is how someone writes their own name, and folding it meant
        # "Admin_Eorico" came back as "admin_eorico" on every screen.
        # `Profile` derives the lowercase key that carries uniqueness.
        username = username.strip()

        if self.profiles.by_email(email) is not None:
            raise ConflictError("An account already uses that email address.")
        if self.profiles.by_username(username) is not None:
            raise ConflictError("That username is taken.")

        # The role asked for is the role created. Registration is open, so an
        # administrator account can be made by anyone who reaches the form -
        # see `docs/REQUIREMENTS.md` if that needs narrowing to an invite or a
        # school email domain later.
        effective_role = role
        if learning_area_id is not None and self.learning_areas.get(learning_area_id) is None:
            raise ValidationError("That learning area does not exist.")

        # Only a coordinator may hold a learning area, and must hold one.
        if effective_role is UserRole.subject_coordinator and learning_area_id is None:
            raise ValidationError("A coordinator must be scoped to a learning area.")

        # Which kind of administrator, and what they oversee. Checked here as
        # well as in the DTO because this is reachable from the bootstrap
        # script, which does not come through one.
        role_details = self.role_details.for_administrator(effective_role, admin_type, department_id)

        school_id = school_id or (school.id if (school := self.schools.current()) else None)

        credentials = self.gateway.prepare_account(email, password)
        profile = self.profiles.add(
            Profile(
                id=credentials.id,
                role=effective_role,
                last_name=last_name,
                first_name=first_name,
                middle_initial=middle_initial,
                suffix=suffix,
                sex=sex,
                username=username,
                email=email,
                school_id=school_id,
                password_hash=credentials.password_hash,
                administrator_profile=role_details,
                # `require_confirmation=False` is for the first administrator,
                # created on the server by whoever is setting the system up:
                # there is nobody to grant them access and SMTP may not be
                # configured yet, so a code they could never receive would lock
                # the system before it opened.
                email_confirmed_at=None if require_confirmation else datetime.now(timezone.utc),
            )
        )

        if effective_role is UserRole.subject_coordinator:
            self.role_details.assign_learning_area(profile, learning_area_id)

        # Nobody signs in until they have entered the code, which is what
        # proves the address belongs to them - it is the address every report
        # is sent to.
        if require_confirmation:
            pending = self.gateway.issue_signup_code(profile)
            self.mailer.send(
                confirmation_message(
                    to=email,
                    name=first_name,
                    code=pending.email_otp,
                    link=pending.action_link,
                )
            )
            logger.info("registration_confirmation_sent", extra={"user_id": str(profile.id)})
        return profile

    def verify_signup_code(self, *, email: str, code: str) -> tuple[AuthSession, Profile]:
        """Finish a registration: confirm the address and sign the person in."""
        session = self.gateway.verify_signup_code(email.strip().lower(), code.strip())
        profile = self._active_profile(session.user.id)
        logger.info("signup_verified", extra={"user_id": str(profile.id)})
        return session, profile

    def resend_signup_code(self, *, email: str) -> None:
        """Mail a fresh code, superseding any still outstanding.

        Silent about whether the address is registered, for the same reason
        `request_password_reset` is.
        """
        profile = self.profiles.by_email(email.strip().lower())
        if profile is None or profile.email_confirmed_at is not None:
            logger.info("resend_code_not_applicable")
            return

        pending = self.gateway.issue_signup_code(profile)
        try:
            self.mailer.send(
                confirmation_message(
                    to=profile.email or "",
                    name=profile.first_name,
                    code=pending.email_otp,
                    link=pending.action_link,
                )
            )
        except Exception:
            logger.exception("resend_code_send_failed")

    def sign_in(
        self,
        *,
        password: str,
        email: str | None = None,
        username: str | None = None,
    ) -> tuple[AuthSession, Profile]:
        """Exchange credentials for a session, and refuse a disabled account.

        The school's own notion of an active member of staff is checked on top
        of the password: a deactivated account gets no session even though its
        password is still valid.

        A username is resolved to its address first, because accounts are keyed
        by email. An unknown username reads exactly like a wrong password, so
        the form cannot be used to find out which names are taken.
        """
        address = self._address_for(email=email, username=username)
        session = self.gateway.sign_in(address, password)
        profile = self._active_profile(session.user.id)
        logger.info(
            "sign_in",
            extra={
                "user_id": str(profile.id),
                "user_name": profile.username,
                "role": profile.role.value,
            },
        )
        return session, profile

    def _address_for(self, *, email: str | None, username: str | None) -> str:
        if email:
            return email.strip().lower()

        if not username:
            raise ValidationError("Enter an email address or a username.")

        profile = self.profiles.by_username(username)
        if profile is None or not profile.email:
            # Same reasoning as an unknown address: refuse in the time a real
            # attempt would take, so the clock reveals nothing either.
            waste_a_verification()
            logger.info("sign_in_unknown_username")
            raise AuthenticationError(SIGN_IN_REFUSED)

        return profile.email

    def refresh(self, *, refresh_token: str) -> tuple[AuthSession, Profile]:
        """Renew a session, re-checking the profile so access can be revoked."""
        session = self.gateway.refresh(refresh_token)
        return session, self._active_profile(session.user.id)

    def sign_out(self, *, access_token: str) -> None:
        self.gateway.sign_out(access_token)

    def _active_profile(self, user_id: uuid.UUID) -> Profile:
        profile = self.profiles.get(user_id)
        if profile is None:
            raise AuthenticationError("That account is not set up for this school.")
        if not profile.is_active:
            raise PermissionDeniedError("That account has been deactivated. Ask an administrator.")

        # Name the caller for the rest of this request.
        #
        # Signing in, confirming a code and refreshing all establish an
        # identity without going through `get_current_user` - there is no
        # bearer token on those requests - so without this the one line that
        # records somebody signing in would say `anon`, which is the line you
        # most want a name on.
        user_id_var.set(str(profile.id))
        return profile

    def request_password_reset(self, email: str) -> None:
        """Always succeeds from the caller's point of view.

        Confirming whether an address is registered would let anyone enumerate
        the school's accounts.
        """
        target = email.strip().lower()
        profile = self.profiles.by_email(target)
        if profile is None:
            logger.info("password_reset_unknown_address")
            return

        link = self.gateway.issue_recovery(profile)
        try:
            self.mailer.send(password_reset_message(to=target, link=link))
        except Exception:
            # A mail failure is not the caller's problem to solve, and telling
            # them would leak that the address exists.
            logger.exception("password_reset_send_failed")

    def complete_password_reset(self, *, token: str, password: str) -> Profile:
        """Set a new password from a reset link.

        The reset page used to be unable to finish the job it looked like it
        finished, because this step lived outside the system. It does not now.
        """
        profile = self.gateway.complete_recovery(token.strip(), password)
        logger.info("password_reset_completed", extra={"user_id": str(profile.id)})
        return profile
