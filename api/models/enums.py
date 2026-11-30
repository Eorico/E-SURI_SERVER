"""Domain enumerations and the constants tied to them.

Kept apart from `documents.py` so services and DTOs can import the vocabulary
without pulling in the document models or the database driver.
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


class TermStatus(str, enum.Enum):
    """A term is open for scanning and encoding, or closed to it."""

    open = "open"
    closed = "closed"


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


class AssessmentType(str, enum.Enum):
    pre = "pre"
    st1 = "st1"
    st2 = "st2"
    term = "term"
    post = "post"


class AssessmentStatus(str, enum.Enum):
    draft = "draft"
    scheduled = "scheduled"
    in_progress = "in_progress"
    completed = "completed"


class SubmissionStatus(str, enum.Enum):
    missing = "missing"
    review = "review"
    approved = "approved"


class ResponseFlag(str, enum.Enum):
    none = "none"
    blank = "blank"
    multiple = "multiple"


class MasteryLevel(str, enum.Enum):
    not_proficient = "Not Proficient"
    low_proficient = "Low Proficient"
    nearly_proficient = "Nearly Proficient"
    proficient = "Proficient"
    highly_proficient = "Highly Proficient"


class InstructionalAssistance(str, enum.Enum):
    reteach = "Reteach"
    remediation = "Remediation"
    intervention = "Intervention"
    enhancement = "Enhancement"
    advancement = "Advancement"


class InterventionActivity(str, enum.Enum):
    """Planned interventions — the Coordinator may pick several."""

    reteaching = "Reteaching"
    alternative_strategies = "Using alternative instructional strategies"
    task_analysis = "Task analysis"
    additional_practice = "Additional practice"
    one_on_one_tutoring = "One-on-one tutoring"
    other = "Other"


class InterventionMode(str, enum.Enum):
    """Mode of intervention — exactly one."""

    add_on = "Add-on"
    pull_out = "Pull-out"
    built_in = "Built-in"


class CertificateType(str, enum.Enum):
    completion = "completion"
    participation = "participation"


class CertificateStatus(str, enum.Enum):
    pending = "pending"
    released = "released"
    revoked = "revoked"


class EnrollmentStatus(str, enum.Enum):
    active = "active"
    transferred = "transferred"
    dropped = "dropped"


class TemplateStatus(str, enum.Enum):
    """An uploaded report template moves draft -> active -> archived."""

    draft = "draft"
    active = "active"
    archived = "archived"
    rejected = "rejected"


class MappingSource(str, enum.Enum):
    ai = "ai"
    heuristic = "heuristic"
    manual = "manual"


class ReportStatus(str, enum.Enum):
    draft = "draft"
    submitted = "submitted"
    reviewed = "reviewed"
    approved = "approved"


# --------------------------------------------------------------------------- #
# Constants bound to the enums                                                  #
# --------------------------------------------------------------------------- #

#: Item count is fixed by assessment type and is never entered by hand.
ITEM_COUNT_BY_TYPE: dict[AssessmentType, int] = {
    AssessmentType.pre: 60,
    AssessmentType.st1: 30,
    AssessmentType.st2: 30,
    AssessmentType.term: 60,
    AssessmentType.post: 60,
}

ASSESSMENT_LABELS: dict[AssessmentType, str] = {
    AssessmentType.pre: "Pre-Test",
    AssessmentType.st1: "Summative Test 1",
    AssessmentType.st2: "Summative Test 2",
    AssessmentType.term: "End Term Examination",
    AssessmentType.post: "Post-Test",
}

#: The printed sheets carry five bubbles per item.
ANSWER_OPTIONS: tuple[str, ...] = ("A", "B", "C", "D", "E")

#: A Completion certificate needs an approved submission for all of these.
REQUIRED_FOR_COMPLETION: frozenset[AssessmentType] = frozenset(AssessmentType)

#: The EQWART sheet has columns B..V for sections.
MAX_SECTIONS_PER_LEARNING_AREA = 21

#: Table 2 of the EQWART sheet has rows for examinees 1..70.
MAX_EXAMINEES_PER_SECTION = 70

#: How many least-mastered competencies the Coordinator encodes.
LEAST_MASTERED_COUNT = 5
