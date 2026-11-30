"""Request and response bodies for the school's structure, terms and classes.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import Field, field_validator

from api.school.domain.model import TermStatus
from api.shared.interface.schemas import DTO, SAFE_SLUG, ORMDto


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
