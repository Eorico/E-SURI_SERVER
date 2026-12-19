"""Request and response bodies for sign-in, registration and the caller's profile.
"""

from __future__ import annotations

import uuid
from typing import ClassVar

from pydantic import EmailStr, Field, field_validator, model_validator

from api.identity.domain.account import Sex
from api.identity.domain.roles import AdminType, UserRole
from api.shared.interface.schemas import DTO, SAFE_NAME, SAFE_SLUG, ORMDto


class NameParts(DTO):
    """A person's name, as DepEd records it.

    Stored in parts because every official list sorts on the surname and the
    middle initial is printed separately; a single `full_name` string cannot be
    split back apart reliably (compound surnames like "Dela Cruz" break it).
    """

    last_name: str = Field(min_length=1, max_length=80)
    first_name: str = Field(min_length=1, max_length=80)
    middle_initial: str | None = Field(default=None, max_length=8)
    #: DepEd's "name extension": Jr., Sr., III. Optional - most staff have none.
    suffix: str | None = Field(default=None, max_length=16)

    @field_validator("last_name", "first_name", "middle_initial", "suffix")
    @classmethod
    def _clean(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            return None
        if not SAFE_NAME.match(value):
            raise ValueError("That name contains characters we cannot accept")
        return value


class RegisterRequest(NameParts):
    username: str = Field(min_length=3, max_length=64)
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    #: Required of every role: male or female.
    sex: Sex
    role: UserRole = UserRole.subject_teacher
    school_id: uuid.UUID | None = None
    #: Required for a subject coordinator: the subject they are responsible for.
    learning_area_id: uuid.UUID | None = None
    #: Which kind of administrator. Required when the role is `administrator`
    #: and refused otherwise - it is what decides which dashboard they land on
    #: and how far their reports reach.
    admin_type: AdminType | None = None
    #: Required for a master teacher, refused for everyone else: the other two
    #: administrator types see the whole school, so there is nothing to scope.
    department_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _position_is_complete(self):
        """The combinations the account spec allows, refused at the edge.

        The service checks these too - it is reachable from scripts, which do
        not come through a DTO - but refusing here means the form gets a
        field-level error rather than a generic failure.
        """
        if self.role is UserRole.administrator:
            if self.admin_type is None:
                raise ValueError("Choose which kind of administrator this account is.")
        elif self.admin_type is not None:
            raise ValueError("Only an administrator account has an administrator type.")

        if self.admin_type is AdminType.master_teacher:
            if self.department_id is None:
                raise ValueError("A master teacher oversees one department; choose it.")
        elif self.department_id is not None:
            raise ValueError(
                "Only a master teacher is scoped to a department - an assessment "
                "coordinator and a school head see the whole school."
            )
        return self

    @field_validator("username")
    @classmethod
    def _slug(cls, value: str) -> str:
        if not SAFE_SLUG.match(value):
            raise ValueError("Use letters, numbers, dot, dash or underscore only")
        return value.lower()

    @field_validator("password")
    @classmethod
    def _strength(cls, value: str) -> str:
        if not any(ch.isdigit() for ch in value):
            raise ValueError("Include at least one number")
        if not any(not ch.isalnum() for ch in value):
            raise ValueError("Include at least one symbol")
        return value


class LoginRequest(DTO):
    """Sign in with an email address, or with a username.

    Administrators sign in by username; everyone else uses their school email.
    Exactly one of the two is required - accepting both would leave it ambiguous
    which identifies the account when they disagree.
    """

    email: EmailStr | None = None
    username: str | None = Field(default=None, min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("username")
    @classmethod
    def _slug(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().lower()
        if not value:
            return None
        if not SAFE_SLUG.match(value):
            raise ValueError("Use letters, numbers, dot, dash or underscore only")
        return value

    @model_validator(mode="after")
    def _exactly_one_identifier(self) -> "LoginRequest":
        if bool(self.email) == bool(self.username):
            raise ValueError("Provide either an email address or a username, not both")
        return self


class VerifyCodeRequest(DTO):
    """The six digits mailed at registration."""

    email: EmailStr
    code: str = Field(min_length=4, max_length=12)

    @field_validator("code")
    @classmethod
    def _digits(cls, value: str) -> str:
        # People paste it with a space in the middle, and that is not an error.
        value = "".join(ch for ch in value if ch.isdigit())
        if not value:
            raise ValueError("Enter the code from your email")
        return value


class RefreshRequest(DTO):
    refresh_token: str = Field(min_length=10, max_length=2048)


class PasswordResetRequest(DTO):
    email: EmailStr


class PasswordResetConfirm(DTO):
    """The token from a reset link, and the password to set with it.

    New: this step used to be hosted by the sign-in provider, so the API never
    saw it. Authentication is this server's now, so the whole flow is.
    """

    token: str = Field(min_length=16, max_length=512)
    password: str = Field(min_length=12, max_length=128)


class ResendCodeRequest(DTO):
    """Ask for a fresh registration code, replacing any still outstanding."""

    email: EmailStr


class ProfileOut(ORMDto):
    id: uuid.UUID
    role: UserRole
    #: The role in full, as stored: "administrator/assessment-coordinator".
    #: `role` and `admin_type` carry the same thing split in two, and stay
    #: because that is what the client already reads.
    role_name: str
    last_name: str
    first_name: str
    middle_initial: str | None = None
    suffix: str | None = None
    #: Null only for an account registered before it was asked.
    sex: Sex | None = None
    #: Assembled by the model from the parts above, so the UI never has to.
    full_name: str
    formal_name: str
    username: str | None = None
    email: str | None = None
    phone: str | None = None
    is_active: bool
    school_id: uuid.UUID | None = None
    #: Present for a subject coordinator; null for every other role, because
    #: it is embedded beside the profile rather than stored on it.
    learning_area_id: uuid.UUID | None = None
    #: Which kind of administrator, and the department a master teacher
    #: oversees. Both null for every other role. The client needs them to send
    #: an administrator to the right dashboard - the three share a role but not
    #: a workspace - and to scope what it shows them.
    admin_type: AdminType | None = None
    department_id: uuid.UUID | None = None
    #: The department's name, so a master teacher's workspace can say
    #: "Science" rather than "your department". Filled by the route - the
    #: document holds only the id, and denormalising the name onto the profile
    #: would leave it stale the first time a department is renamed.
    department_name: str | None = None
    #: A short-lived signed link to the profile photo, or null if there is
    #: none. Signed per response, because it expires.
    avatar_url: str | None = None
    #: What this account may do, so the interface can leave out what it
    #: cannot use. Advisory only - every route enforces the same rules
    #: server-side, so ignoring this list gains a client nothing.
    permissions: list[str] = []

    @field_validator("role_name", mode="before")
    @classmethod
    def _spelled_out(cls, value):
        return str(value)


class ProfileUpdate(DTO):
    """Only what a person may change about themselves. Role is not here."""

    last_name: str | None = Field(default=None, min_length=1, max_length=80)
    first_name: str | None = Field(default=None, min_length=1, max_length=80)
    middle_initial: str | None = Field(default=None, max_length=8)
    suffix: str | None = Field(default=None, max_length=16)
    phone: str | None = Field(default=None, max_length=32)
    #: So an account made before registration asked can still answer.
    sex: Sex | None = None

    #: The parts a person may empty. Clearing a middle initial or an extension
    #: is a real edit; clearing a surname or a sex is not, so a null there
    #: means "leave it as it is".
    CLEARABLE: ClassVar[frozenset[str]] = frozenset({"middle_initial", "suffix", "phone"})

    def changes(self) -> dict:
        """The fields that were sent, as they should be written.

        Built from what was *set* rather than from what is not null: with
        `exclude_none`, an emptied middle initial was dropped as if it had
        never been sent, so it could never be removed.
        """
        sent = self.model_dump(exclude_unset=True)
        return {
            field: value
            for field, value in sent.items()
            if value is not None or field in self.CLEARABLE
        }

    @field_validator("last_name", "first_name", "middle_initial", "suffix")
    @classmethod
    def _clean(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            return None
        if not SAFE_NAME.match(value):
            raise ValueError("That name contains characters we cannot accept")
        return value


class SessionOut(ORMDto):
    """What the browser stores after signing in or refreshing.

    The tokens are issued by this API, which is the only party holding the
    signing key and the database credential. The profile rides along so
    the app can render the right workspace without a second round trip.
    """

    profile: ProfileOut
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
