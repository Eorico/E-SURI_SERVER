"""Who someone is at the school: the three roles, the three kinds of
administrator, and `RoleName`, the two written out in full.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import ClassVar


class AdminType(str, enum.Enum):
    """What kind of administrator someone is.

    All three hold the `administrator` role and everything a subject teacher
    can do; they differ in how far they can see and what they may close.

    - `assessment_coordinator` runs the cycle: opens and closes a term, sees
      every report, releases certificates.
    - `master_teacher` sees their own department and nothing else - the filter
      that makes their analytics useful rather than school-wide noise.
    - `school_head` reads the overall EQWART and downloads it; they do not
      administer the cycle.
    """

    assessment_coordinator = "assessment_coordinator"
    master_teacher = "master_teacher"
    school_head = "school_head"


class UserRole(str, enum.Enum):
    """The three roles in the capstone document.

    `administrator` is split further by `AdminType`: an assessment
    coordinator, a master teacher and a school head all hold this role but
    see different amounts of the school.
    """

    subject_teacher = "subject_teacher"
    subject_coordinator = "subject_coordinator"
    administrator = "administrator"

    @property
    def group(self) -> str:
        """The family a role belongs to: the first half of its stored name."""
        return "administrator" if self is UserRole.administrator else "teacher"


@dataclass(frozen=True)
class RoleName:
    """A role spelled out in full, the way the database stores it.

    `administrator` alone does not say what someone may do - the kind of
    administrator does - so the stored role names both halves:

        teacher/subject-teacher
        teacher/subject-coordinator
        administrator/assessment-coordinator
        administrator/master-teacher
        administrator/school-head

    A value object: two with the same parts are the same name, it cannot be
    changed once made, and it refuses an impossible pairing - an administrator
    without a kind, or a kind on someone who is not one - on construction.
    """

    role: UserRole
    admin_type: AdminType | None = None

    SEPARATOR: ClassVar[str] = "/"

    def __post_init__(self) -> None:
        if self.role is UserRole.administrator and self.admin_type is None:
            raise ValueError(
                "An administrator must be an assessment coordinator, a master teacher "
                "or a school head."
            )
        if self.role is not UserRole.administrator and self.admin_type is not None:
            raise ValueError("Only an administrator has a kind of administrator.")

    def __str__(self) -> str:
        specific = self.admin_type or self.role
        return f"{self.role.group}{self.SEPARATOR}{_slug(specific.value)}"

    @classmethod
    def parse(cls, stored: str, *, legacy_kind: AdminType | None = None) -> "RoleName":
        """Read a stored role, in today's form or the older single word.

        Older documents say only `administrator` and keep the kind beside it,
        which is what `legacy_kind` is for.
        """
        if cls.SEPARATOR not in stored:
            role = UserRole(stored)
            return cls(role, legacy_kind if role is UserRole.administrator else None)
        group, specific = stored.split(cls.SEPARATOR, 1)
        value = specific.replace("-", "_")
        if group == UserRole.administrator.group:
            return cls(UserRole.administrator, AdminType(value))
        return cls(UserRole(value))

    @classmethod
    def all_for(cls, role: UserRole) -> list[str]:
        """Every stored spelling of one role - for a query that filters on it.

        Includes the older single word, so records not yet migrated still match.
        """
        kinds: list[AdminType | None] = list(AdminType) if role is UserRole.administrator else [None]
        return [str(cls(role, kind)) for kind in kinds] + [role.value]


def _slug(value: str) -> str:
    return value.replace("_", "-")
