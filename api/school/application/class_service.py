"""Classes, sections and rosters.

A class is one learning area taught to one section for a school year, which is
exactly how the EQWART workbook is organised. Visibility rules live here so no
controller has to reason about who may see what (SRP).
"""

from __future__ import annotations

import secrets
import uuid
from datetime import date

from api.school.domain import access
from api.school.domain.access import Viewer
from api.school.domain.model import Class, Enrollment, EnrollmentStatus, Section, Student
from api.school.infrastructure.class_repository import ClassRepository
from api.school.infrastructure.school_repository import (
    LearningAreaRepository,
    SchoolRepository,
    SectionRepository,
)
from api.school.infrastructure.student_repository import EnrollmentRepository, StudentRepository
from api.school.infrastructure.term_repository import TermRepository
from api.shared.domain.errors import ConflictError, NotFoundError, PermissionDeniedError


class ClassService:
    def __init__(
        self,
        classes: ClassRepository,
        sections: SectionRepository,
        learning_areas: LearningAreaRepository,
        students: StudentRepository,
        enrollments: EnrollmentRepository,
        terms: TermRepository | None = None,
        schools: SchoolRepository | None = None,
    ):
        self.classes = classes
        self.sections = sections
        self.learning_areas = learning_areas
        self.students = students
        self.enrollments = enrollments
        #: Optional so the existing tests that build this service by hand keep
        #: working; when absent a class simply carries no term, which is what
        #: happened everywhere before.
        self.terms = terms
        self.schools = schools

    # --- reads ------------------------------------------------------------
    def visible_to(self, principal: Viewer) -> list[Class]:
        """Teachers see their own classes; coordinators their learning area;
        administrators everything."""
        if access.sees_every_class(principal):
            return self.classes.all_full()
        area = access.coordinated_area(principal)
        if area is not None:
            return self.classes.by_learning_area(area, self._school_year())
        return self.classes.by_teacher(principal.id)

    def get_for(self, principal: Viewer, class_id: uuid.UUID) -> Class:
        record = self.classes.get_full(class_id)
        if record is None:
            raise NotFoundError("That class does not exist.")
        self.assert_can_view(principal, record)
        return record

    def assert_can_view(self, principal: Viewer, record: Class) -> None:
        if not access.can_view(principal, record):
            raise PermissionDeniedError("This class belongs to another teacher.")

    def assert_can_edit(self, principal: Viewer, record: Class) -> None:
        """Only the owning teacher — or an administrator — may change a class."""
        if not access.can_edit(principal, record):
            raise PermissionDeniedError("Only the subject teacher can change this class.")

    def roster(self, principal: Viewer, class_id: uuid.UUID) -> list[Student]:
        self.get_for(principal, class_id)
        return self.classes.roster(class_id)

    # --- writes -----------------------------------------------------------
    def create(
        self,
        principal: Viewer,
        *,
        section_id: uuid.UUID,
        learning_area_id: uuid.UUID,
        school_year: str,
    ) -> Class:
        section = self.sections.get(section_id)
        if section is None:
            raise NotFoundError("That section does not exist.")
        if self.learning_areas.get(learning_area_id) is None:
            raise NotFoundError("That learning area does not exist.")

        if self.classes.exists(
            section_id=section_id, learning_area_id=learning_area_id, school_year=school_year
        ):
            raise ConflictError("That section already has a class for this learning area.")

        record = Class(
            section_id=section_id,
            learning_area_id=learning_area_id,
            teacher_id=principal.id,
            class_code=self._unique_code(section),
            school_year=school_year,
            # A class belongs to a term, not just to a year. Without this the
            # field stayed null on every class ever created: `Term.class_count`
            # always read zero, and switching terms showed the same data,
            # because there was nothing recorded to tell the cycles apart.
            term_id=self._open_term_id(),
        )
        return self.classes.add(record)

    def _open_term_id(self) -> uuid.UUID | None:
        """The term a new class belongs to: whichever one is open."""
        if self.terms is None or self.schools is None:
            return None
        school = self.schools.current()
        if school is None:
            return None
        term = self.terms.active(school.id)
        return term.id if term else None

    def enroll(
        self, principal: Viewer, class_id: uuid.UUID, student_ids: list[uuid.UUID]
    ) -> list[Enrollment]:
        """Enrol learners into the class's section, skipping anyone already there."""
        record = self.classes.get_full(class_id)
        if record is None:
            raise NotFoundError("That class does not exist.")
        self.assert_can_edit(principal, record)

        existing = {
            enrollment.student_id
            for enrollment in self.enrollments.active_in_section(record.section_id)
        }
        # Both membership checks are sets resolved up front, so enrolling a
        # whole section is two queries rather than two per learner.
        real = self.students.existing_ids(list(student_ids))
        fresh = [
            Enrollment(
                student_id=student_id,
                section_id=record.section_id,
                status=EnrollmentStatus.active,
            )
            for student_id in student_ids
            if student_id not in existing and student_id in real
        ]
        return self.enrollments.add_all(fresh) if fresh else []

    # --- helpers ----------------------------------------------------------
    def _unique_code(self, section: Section) -> str:
        slug = "".join(ch for ch in section.name.upper() if ch.isalnum())[:8] or "CLASS"
        for _ in range(8):
            code = f"{slug}-{secrets.token_hex(2).upper()}"
            if self.classes.by_code(code) is None:
                return code
        raise ConflictError("Could not allocate a unique class code. Try again.")

    @staticmethod
    def _school_year() -> str:
        """The school year a coordinator's class list is drawn from: the current one.

        A school year starts in June, so May still belongs to the year before.
        """
        today = date.today()
        start = today.year if today.month >= 6 else today.year - 1
        return f"{start}-{start + 1}"
