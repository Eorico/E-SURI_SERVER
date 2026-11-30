"""The school's structure: departments, terms, learning areas, sections,
learners, their enrolments, and the classes that pair a section with a subject.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from pydantic import Field

from api.identity.domain.account import Profile
from api.shared.domain.model import TimestampedDoc


class TermStatus(str, enum.Enum):
    """A term is open for scanning and encoding, or closed to it."""

    open = "open"
    closed = "closed"


class EnrollmentStatus(str, enum.Enum):
    active = "active"
    transferred = "transferred"
    dropped = "dropped"


#: The EQWART sheet has columns B..V for sections.
MAX_SECTIONS_PER_LEARNING_AREA = 21


#: Table 2 of the EQWART sheet has rows for examinees 1..70.
MAX_EXAMINEES_PER_SECTION = 70


class School(TimestampedDoc):
    name: str
    division: str | None = None
    cluster: str | None = None
    school_year: str


class Department(TimestampedDoc):
    """A grouping of subjects, e.g. "Science" or "Math & PE".

    It exists for one reason: a master teacher sees their department and
    nothing else, so the department is what their reports are filtered by.
    """

    school_id: uuid.UUID
    code: str
    name: str


class Term(TimestampedDoc):
    """One assessment cycle: a term within a school year.

    A teacher's subjects and sections change every term, so a class belongs to
    a term rather than to a year - that is what stops last term's roster
    following them into this one.

    Only an assessment coordinator opens or closes one. Closing is what makes a
    cycle final: no more scanning into it.
    """

    school_id: uuid.UUID
    school_year: str
    term_no: int = Field(ge=1, le=4)
    status: TermStatus = TermStatus.open
    opened_at: datetime | None = None
    closed_at: datetime | None = None
    closed_by: uuid.UUID | None = None

    @property
    def label(self) -> str:
        return f"Term {self.term_no} · {self.school_year}"


class LearningArea(TimestampedDoc):
    """One subject, and one sheet in the EQWART workbook."""

    school_id: uuid.UUID
    code: str
    name: str
    #: Worksheet tab in the EQWART template, e.g. "Gen Math".
    sheet_name: str
    grade_level: int = 11
    #: Which department this subject reports under. Optional because a school
    #: may add a subject before deciding where it sits.
    department_id: uuid.UUID | None = None

    #: Hydration slots.
    school: School | None = Field(default=None, exclude=True)
    department: Department | None = Field(default=None, exclude=True)


class Section(TimestampedDoc):
    """A class group of learners, e.g. "ACAD ASSH 11-1"."""

    school_id: uuid.UUID
    name: str
    grade_level: int = 11
    school_year: str
    #: Display order in the EQWART sheet (column B..V).
    position: int = 0


class Student(TimestampedDoc):
    school_id: uuid.UUID
    student_no: str
    full_name: str


class Enrollment(TimestampedDoc):
    """A learner belongs to one section, and through it to every class it takes.

    Its own collection, not embedded: a roster is read by section without the
    learner, and a learner's sections are read without the section.
    """

    student_id: uuid.UUID
    section_id: uuid.UUID
    status: EnrollmentStatus = EnrollmentStatus.active

    #: Hydration slots.
    student: Student | None = Field(default=None, exclude=True)
    section: Section | None = Field(default=None, exclude=True)


class Class(TimestampedDoc):
    """One learning area taught to one section for a term."""

    section_id: uuid.UUID
    learning_area_id: uuid.UUID
    teacher_id: uuid.UUID
    class_code: str
    school_year: str
    #: The cycle this class belongs to. A teacher's subjects and sections
    #: change each term, so the pairing is per term, not per year.
    term_id: uuid.UUID | None = None

    #: Hydration slots, filled by `ClassRepository.hydrate` with one batched
    #: query per relation however many classes are being loaded.
    section: Section | None = Field(default=None, exclude=True)
    learning_area: LearningArea | None = Field(default=None, exclude=True)
    teacher: Profile | None = Field(default=None, exclude=True)
    term: Term | None = Field(default=None, exclude=True)
