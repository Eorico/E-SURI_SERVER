"""Request and response DTOs for every endpoint.

Validation lives in the field constraints, so a malformed or oversized payload
is rejected before any service or query sees it.
"""

from __future__ import annotations

import re
import uuid
# `date` is aliased because two DTOs expose a field of that name, which
# would otherwise shadow the type in their own annotations.
from datetime import date as date_type, datetime

from pydantic import EmailStr, Field, field_validator, model_validator

from api.models.enums import (
    AdminType,
    AssessmentStatus,
    AssessmentType,
    CertificateStatus,
    CertificateType,
    InstructionalAssistance,
    InterventionActivity,
    InterventionMode,
    MappingSource,
    MasteryLevel,
    ReportStatus,
    SubmissionStatus,
    TemplateStatus,
    TermStatus,
    UserRole,
)
from dto.common import DTO, ORMDto

#: Usernames and codes are restricted so they can never carry markup or SQL.
SAFE_SLUG = re.compile(r"^[A-Za-z0-9._-]+$")
SAFE_NAME = re.compile(r"^[\w\s.,'()\-ÑñÁÉÍÓÚáéíóú]+$", re.UNICODE)


# --------------------------------------------------------------------------- #
# Auth                                                                         #
# --------------------------------------------------------------------------- #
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


# --------------------------------------------------------------------------- #
# Terms                                                                        #
# --------------------------------------------------------------------------- #
class TermOut(ORMDto):
    id: uuid.UUID
    school_year: str
    term_no: int
    status: TermStatus
    #: "Term 1 · 2026-2027", assembled on the document so every surface that
    #: names a term names it the same way.
    label: str
    opened_at: datetime | None = None
    closed_at: datetime | None = None
    #: Classes recorded in this term. The cheapest honest answer to "is there
    #: anything in here?", which is what decides whether closing it is safe.
    class_count: int = 0
    created_at: datetime


class TermCreate(DTO):
    #: Either the starting year ("2026") or the full range ("2026-2027"). The
    #: server normalises it, so the client never has to build the string.
    school_year: str = Field(min_length=4, max_length=16)
    term_no: int = Field(default=1, ge=1, le=4)


class SchoolYearPreview(DTO):
    """What a typed year will be stored as, so the form can show it."""

    school_year: str


# --------------------------------------------------------------------------- #
# Organisation                                                                 #
# --------------------------------------------------------------------------- #
class SchoolOut(ORMDto):
    id: uuid.UUID
    name: str
    division: str | None = None
    cluster: str | None = None
    school_year: str


class DepartmentOut(ORMDto):
    id: uuid.UUID
    code: str
    name: str


class SignupOptions(ORMDto):
    """What the registration form needs before anyone has an account.

    Names only - no counts, no staff, nothing about who holds which post. A
    school's departments and subjects are its published curriculum, so this
    reveals nothing the prospectus does not, while anything that would say who
    works there stays behind authentication.
    """

    departments: list[DepartmentOut]
    learning_areas: list[LearningAreaOut]


class LearningAreaOut(ORMDto):
    id: uuid.UUID
    code: str
    name: str
    sheet_name: str
    grade_level: int


class LearningAreaCreate(DTO):
    """A new subject. Creating one adds its sheet to the EQWART workbook."""

    name: str = Field(min_length=2, max_length=160)
    code: str = Field(min_length=2, max_length=32)
    #: The worksheet tab this subject writes into. Defaults to the name.
    sheet_name: str | None = Field(default=None, max_length=64)
    grade_level: int = Field(default=11, ge=7, le=12)

    @field_validator("code")
    @classmethod
    def _code(cls, value: str) -> str:
        value = value.strip().upper()
        if not SAFE_SLUG.match(value):
            raise ValueError("Use letters, numbers, dot, dash or underscore only")
        return value

    @field_validator("name", "sheet_name")
    @classmethod
    def _clean(cls, value: str | None) -> str | None:
        return value.strip() if value else None


class SectionOut(ORMDto):
    id: uuid.UUID
    name: str
    grade_level: int
    school_year: str
    position: int


class StudentOut(ORMDto):
    id: uuid.UUID
    student_no: str
    full_name: str


class ClassCreate(DTO):
    section_id: uuid.UUID
    learning_area_id: uuid.UUID
    school_year: str = Field(min_length=4, max_length=16)


class ClassOut(ORMDto):
    id: uuid.UUID
    class_code: str
    school_year: str
    teacher_id: uuid.UUID
    section: SectionOut
    learning_area: LearningAreaOut
    created_at: datetime


class EnrollRequest(DTO):
    student_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)


# --------------------------------------------------------------------------- #
# Assessments                                                                  #
# --------------------------------------------------------------------------- #
class AssessmentCreate(DTO):
    class_id: uuid.UUID
    type: AssessmentType
    title: str | None = Field(default=None, max_length=160)
    date: date_type | None = None


class AssessmentOut(ORMDto):
    id: uuid.UUID
    title: str
    type: AssessmentType
    class_id: uuid.UUID
    item_count: int
    test_code: str
    options: str
    date: date_type | None = None
    status: AssessmentStatus
    key_locked_at: datetime | None = None
    created_at: datetime


class AnswerKeyItem(DTO):
    item_no: int = Field(ge=1, le=100)
    correct_option: str = Field(min_length=1, max_length=1)
    competency_id: uuid.UUID | None = None


class AnswerKeyUpsert(DTO):
    answers: list[AnswerKeyItem] = Field(min_length=1, max_length=100)


class AnswerKeyOut(ORMDto):
    item_no: int
    correct_option: str
    points: int
    competency_id: uuid.UUID | None = None


class SheetRequest(DTO):
    student_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)


# --------------------------------------------------------------------------- #
# Scanning                                                                     #
# --------------------------------------------------------------------------- #
class ResponseOut(ORMDto):
    item_no: int
    marked_option: str | None = None
    detected_option: str | None = None
    is_correct: bool
    flag: str


class SubmissionOut(ORMDto):
    id: uuid.UUID
    assessment_id: uuid.UUID
    student_id: uuid.UUID
    score: int | None = None
    status: SubmissionStatus
    flagged_count: int
    scanned_at: datetime | None = None


class ScanResultOut(ORMDto):
    submission: SubmissionOut
    student: StudentOut
    score: int
    possible: int
    percent: float
    flagged_items: list[int]
    responses: list[ResponseOut]


class ResolveFlagsRequest(DTO):
    #: item number -> chosen option, or null to keep it blank.
    decisions: dict[int, str | None] = Field(min_length=1, max_length=100)

    @field_validator("decisions")
    @classmethod
    def _options(cls, value: dict[int, str | None]) -> dict[int, str | None]:
        for item_no, choice in value.items():
            if item_no < 1 or item_no > 100:
                raise ValueError(f"Item {item_no} is out of range")
            if choice is not None and (len(choice) != 1 or not choice.isalpha()):
                raise ValueError(f"Item {item_no}: expected a single letter or null")
        return value


# --------------------------------------------------------------------------- #
# Analysis                                                                     #
# --------------------------------------------------------------------------- #
class ItemAnalysisOut(ORMDto):
    item_no: int
    correct_count: int
    attempted_count: int
    percent_correct: float | None = None
    rank: int | None = None
    discrimination_index: float | None = None
    mastery_level: MasteryLevel | None = None
    instructional_assistance: InstructionalAssistance | None = None
    distribution: dict[str, int] | None = None


class ScoreSummaryOut(ORMDto):
    paper_count: int
    item_count: int
    possible_points: int
    minimum: int
    maximum: int
    mean: float
    median: float
    stdev: float
    mps: float
    at_or_above_75: int
    below_75: int
    band_counts: dict[str, int]


# --------------------------------------------------------------------------- #
# EQWART                                                                       #
# --------------------------------------------------------------------------- #
class LeastMasteredIn(DTO):
    position: int = Field(ge=1, le=5)
    competency_text: str = Field(min_length=3, max_length=1000)
    competency_id: uuid.UUID | None = None


class LeastMasteredOut(ORMDto):
    position: int
    rank_value: int | None = None
    item_no: int | None = None
    competency_text: str | None = None
    competency_id: uuid.UUID | None = None


class InterventionIn(DTO):
    activities: list[InterventionActivity] = Field(min_length=1, max_length=6)
    mode: InterventionMode
    other: str | None = Field(default=None, max_length=500)


class EqwartReportOut(ORMDto):
    id: uuid.UUID
    learning_area_id: uuid.UUID
    assessment_type: AssessmentType
    school_year: str
    status: ReportStatus
    key_teacher_name: str | None = None
    reviewed_by_name: str | None = None
    approved_by_name: str | None = None
    intervention_activities: list[str] | None = None
    intervention_mode: InterventionMode | None = None
    intervention_other: str | None = None
    least_mastered: list[LeastMasteredOut] = []


class SignatoriesIn(DTO):
    key_teacher_name: str | None = Field(default=None, max_length=160)
    reviewed_by_name: str | None = Field(default=None, max_length=160)
    approved_by_name: str | None = Field(default=None, max_length=160)


# --------------------------------------------------------------------------- #
# Certificates                                                                 #
# --------------------------------------------------------------------------- #
class CertificateOut(ORMDto):
    id: uuid.UUID
    student_id: uuid.UUID
    class_id: uuid.UUID
    type: CertificateType
    status: CertificateStatus
    issued_at: datetime | None = None


class CertificateEligibility(ORMDto):
    student_id: uuid.UUID
    student_name: str
    eligible_type: CertificateType
    approved_types: list[AssessmentType]
    missing_types: list[AssessmentType]


class ReleaseCertificatesRequest(DTO):
    student_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)


# --------------------------------------------------------------------------- #
# Report templates (administrator)                                             #
# --------------------------------------------------------------------------- #
class ReportTemplateOut(ORMDto):
    id: uuid.UUID
    name: str
    original_filename: str
    school_year: str
    grade_level: int
    status: TemplateStatus
    mapping_source: MappingSource
    mapping_confidence: float
    dry_run_passed: bool
    mapping_notes: list[str] | None = None
    activated_at: datetime | None = None
    created_at: datetime


class ReportTemplateDetail(ReportTemplateOut):
    #: The full detected mapping, for review before activation.
    mapping: dict | None = None


class TemplateDryRunOut(ORMDto):
    passed: bool
    problems: list[str]
    sheets_checked: int


class MappingOverrideIn(DTO):
    mapping: dict
