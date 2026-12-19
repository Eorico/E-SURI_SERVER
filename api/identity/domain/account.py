"""A member of staff's account - the profile and the credentials are one
document - with the role details embedded beside it.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime, timedelta
from typing import Any, ClassVar

from pydantic import Field, field_validator, model_validator

from api.identity.domain.permissions import permissions_for
from api.identity.domain.roles import AdminType, RoleName, UserRole
from api.shared.domain.model import EmbeddedDoc, TimestampedDoc, utcnow


class Sex(str, enum.Enum):
    """The sex a member of staff gave at registration.

    Asked of every role - subject teacher, coordinator and administrator. It
    has one use in the interface: which teacher mascot keeps them company in
    the sidebar.
    """

    male = "male"
    female = "female"


class CoordinatorAssignment(EmbeddedDoc):
    """The learning area a subject coordinator is responsible for.

    Embedded rather than referenced, so a profile and its role details are one
    document and resolving a caller costs a single read.

    Only a coordinator may hold one. MongoDB has no constraint that can pin a
    sub-document to a role, so that is enforced on the document instead:
    `_assignment_matches_role` below refuses the combination outright.
    """

    learning_area_id: uuid.UUID
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class AdministratorProfile(EmbeddedDoc):
    """Which kind of administrator someone is, and what they oversee.

    `department_id` is required for a master teacher and meaningless for the
    other two - an assessment coordinator and a school head both see the whole
    school, so there is nothing to scope them to. That pairing was a CHECK
    constraint; it is validated here instead.

    In the database the kind is not stored here: it is the second half of the
    profile's role, `administrator/master-teacher`, so there is one place that
    says it. `Profile` puts it back on the way in.
    """

    admin_type: AdminType
    department_id: uuid.UUID | None = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    @model_validator(mode="after")
    def _department_matches_type(self):
        """A master teacher has a department; the other two never do.

        Checked on the model rather than on the field: a field validator does
        not run when the field is simply absent, so a master teacher with no
        department at all - the very case this exists to catch - went through.
        """
        if self.admin_type is AdminType.master_teacher and self.department_id is None:
            raise ValueError("A master teacher must be assigned a department.")
        if self.admin_type is not AdminType.master_teacher and self.department_id is not None:
            raise ValueError(
                "Only a master teacher is scoped to a department; an assessment "
                "coordinator and a school head see the whole school."
            )
        return self


class Profile(TimestampedDoc):
    """A member of staff, and the credentials they sign in with.

    This document *is* the account - there is no separate identity store, so
    `password_hash` and `email_confirmed_at` sit here beside the name. The hash
    is Argon2id and never leaves the server.

    That is also what makes an account impossible to orphan: creating one is a
    single insert, with no second system for it to fall out of step with.

    Role-specific details are embedded beside it - see the two classes above -
    so a teacher's document still carries no field that could not apply to them.

    **The role is stored in full** - `administrator/assessment-coordinator`,
    `teacher/subject-teacher` (see `RoleName`) - so the database says what
    someone is without a second field to read. In memory it stays split into
    `role` and `admin_type`, which is what the permission table and the API
    speak; `_read_stored_role` and `to_bson` translate at the boundary.
    """

    #: Fields stored together: an update to one rewrites the others with it.
    derived_fields: ClassVar[dict[str, tuple[str, ...]]] = {
        "role": ("administrator_profile",),
        "administrator_profile": ("role",),
        "username": ("username_key",),
    }

    role: UserRole = UserRole.subject_teacher
    #: DepEd records a name in parts, and reports sort on the surname, so the
    #: parts are stored and `full_name` is assembled rather than the reverse.
    last_name: str
    first_name: str
    #: One letter for most, but some surnames-as-middle-names need a few.
    middle_initial: str | None = None
    #: DepEd's "name extension": Jr., Sr., III. Most staff have none.
    suffix: str | None = None
    #: Asked at registration. None only on accounts made before it was asked,
    #: which the interface treats as unspecified.
    sex: Sex | None = None
    #: Stored exactly as the person typed it, because it is shown back to them
    #: and "Admin_Eorico" is not "admin_eorico" to the person who chose it.
    username: str | None = None
    #: The lowercase form, carrying the unique index and every lookup.
    #:
    #: Two fields rather than a case-insensitive collation on the index: a
    #: collation only applies when the query repeats it, so one `find` that
    #: forgot would silently miss, and mongomock - which the tests run on -
    #: does not implement collation at all. A derived key behaves the same
    #: everywhere and is visible in the document.
    username_key: str | None = None
    email: str | None = None
    phone: str | None = None
    is_active: bool = True
    school_id: uuid.UUID | None = None
    #: Where the profile photo is stored, not a link to it. A signed URL
    #: lives about an hour, so one written here would be dead by the next
    #: sign-in; the route signs a fresh one on every response.
    avatar_path: str | None = None

    #: Argon2id. Excluded from `model_dump` by default would be wrong - it has
    #: to be stored - so it is the DTOs that leave it out, as they always did.
    password_hash: str | None = None
    #: Set when the person enters the code mailed to them at registration.
    email_confirmed_at: datetime | None = None
    last_sign_in_at: datetime | None = None
    #: Consecutive failures, reset by a successful sign-in. Together with
    #: `locked_until` this is the per-account brake the rate limiter cannot be:
    #: the limiter keys on the client address, so it does not see one account
    #: being ground at from many of them.
    failed_sign_ins: int = 0
    locked_until: datetime | None = None

    @model_validator(mode="before")
    @classmethod
    def _read_stored_role(cls, data: Any) -> Any:
        """Split a stored `administrator/master-teacher` back into its parts.

        The kind goes back into `administrator_profile`, beside the department
        that was stored there. Documents written before the full name - a
        plain `administrator` with the kind inside the sub-document - pass
        through untouched and read exactly as they always did.
        """
        if not isinstance(data, dict):
            return data
        stored = data.get("role")
        if not isinstance(stored, str) or RoleName.SEPARATOR not in stored:
            return data
        name = RoleName.parse(stored)
        data = {**data, "role": name.role.value}
        if name.admin_type is not None:
            details = data.get("administrator_profile")
            details = dict(details) if isinstance(details, dict) else {}
            data["administrator_profile"] = {**details, "admin_type": name.admin_type.value}
        return data

    @model_validator(mode="after")
    def _administrator_has_a_kind(self) -> "Profile":
        """An administrator is always one of the three kinds.

        Assessment coordinator, master teacher or school head - the kind is
        what decides their permissions and their workspace, so an
        administrator without one can sign in and do nothing. The services
        refuse to create one; this refuses to *store* one, which also covers
        a path nobody has written yet. The rule itself lives on `RoleName`.

        A model validator rather than a field validator: a field validator
        never runs for a field that was left at its default, and "left at its
        default" is exactly the case being refused.
        """
        RoleName(self.role, self.admin_type)
        return self

    def to_bson(self) -> dict[str, Any]:
        """Stored with the role in full, and the kind said once - in the role."""
        document = super().to_bson()
        document["role"] = str(self.role_name)
        document["username_key"] = self.username.strip().lower() if self.username else None
        details = document.get("administrator_profile")
        if isinstance(details, dict):
            details.pop("admin_type", None)
        return document

    @model_validator(mode="after")
    def _derive_username_key(self) -> "Profile":
        """Keep `username_key` in step with `username`, always.

        Derived here rather than at each call site so a profile written by a
        seeding script, a migration or a test cannot end up with a key that
        disagrees with the name - which would make the account unfindable at
        sign-in while still holding the unique index.
        """
        key = self.username.strip().lower() if self.username else None
        if key != self.username_key:
            object.__setattr__(self, "username_key", key)
        return self

    @property
    def is_locked(self) -> bool:
        return self.locked_until is not None and self.locked_until > utcnow()

    # --- what happens to an account -----------------------------------------
    def confirm_email(self) -> None:
        """The address is proven. Idempotent: the first proof is the one kept."""
        if self.email_confirmed_at is None:
            self.email_confirmed_at = utcnow()

    def record_sign_in(self) -> None:
        """A successful sign-in clears the failure count.

        Otherwise a teacher who mistypes nine times and then succeeds stays one
        slip from a lock for ever.
        """
        self.last_sign_in_at = utcnow()
        self._unlock()

    def record_failed_sign_in(self, *, lock_after: int, lock_for: timedelta) -> bool:
        """Count a wrong password; returns True if this one locked the account."""
        self.failed_sign_ins += 1
        if self.failed_sign_ins < lock_after:
            return False
        self.locked_until = utcnow() + lock_for
        return True

    def change_password(self, password_hash: str) -> None:
        """A new password also lifts any lock.

        Whoever can set one - from a reset link - has proven more than a
        password attempt would, and leaving them locked out afterwards would
        be absurd.
        """
        self.password_hash = password_hash
        self._unlock()

    def _unlock(self) -> None:
        self.failed_sign_ins = 0
        self.locked_until = None

    coordinator_assignment: CoordinatorAssignment | None = None
    administrator_profile: AdministratorProfile | None = None

    @field_validator("administrator_profile")
    @classmethod
    def _role_details_match_role(cls, value, info):
        """Refuse administrator details on someone who is not an administrator.

        Nothing in the database can enforce this, so it is enforced here.
        Without it a profile could claim a department it has no right to, and
        the department is what decides whose reports a master teacher reads.
        """
        role = info.data.get("role")
        if value is not None and role is not None and role is not UserRole.administrator:
            raise ValueError("Administrator details belong only to an administrator.")
        return value

    @field_validator("coordinator_assignment")
    @classmethod
    def _assignment_matches_role(cls, value, info):
        role = info.data.get("role")
        if value is not None and role is not None and role is not UserRole.subject_coordinator:
            raise ValueError("A coordinator assignment belongs only to a subject coordinator.")
        return value

    @property
    def full_name(self) -> str:
        """Natural order, for greeting someone and for the UI."""
        parts = [self.first_name]
        if self.middle_initial:
            initial = self.middle_initial.strip().rstrip(".")
            parts.append(f"{initial}." if len(initial) == 1 else initial)
        parts.append(self.last_name)
        name = " ".join(part for part in parts if part)
        return f"{name}, {self.suffix}" if self.suffix else name

    @property
    def formal_name(self) -> str:
        """Surname first, which is how every DepEd list is ordered."""
        given = self.first_name
        if self.middle_initial:
            initial = self.middle_initial.strip().rstrip(".")
            given = f"{given} {initial}." if len(initial) == 1 else f"{given} {initial}"
        surname = f"{self.last_name} {self.suffix}" if self.suffix else self.last_name
        return f"{surname}, {given}"

    @property
    def role_name(self) -> RoleName:
        """The role in full - `administrator/school-head` - as it is stored."""
        return RoleName(self.role, self.admin_type)

    @property
    def admin_type(self) -> AdminType | None:
        """Which kind of administrator, or None for every other role."""
        return self.administrator_profile.admin_type if self.administrator_profile else None

    @property
    def department_id(self) -> uuid.UUID | None:
        """The department a master teacher oversees; None for everyone else."""
        return self.administrator_profile.department_id if self.administrator_profile else None

    @property
    def learning_area_id(self) -> uuid.UUID | None:
        """The area a coordinator owns, or None for every other role."""
        return self.coordinator_assignment.learning_area_id if self.coordinator_assignment else None

    @property
    def permissions(self) -> list[str]:
        """Everything this account may do, for the client to read.

        Sent so the interface can leave out what the person cannot use,
        instead of showing a control that answers 403. It is not a security
        boundary and must never be treated as one - every route checks the
        same grant table server-side, and a client that ignores this list gets
        exactly as far as one that honours it.
        """
        return sorted(p.value for p in permissions_for(self.role, self.admin_type))
