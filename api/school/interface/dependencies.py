"""How the school context's services and repositories are built for a request.

Routes depend on what these return and never construct collaborators
themselves (dependency inversion), so swapping an implementation means
changing one provider.
"""

from __future__ import annotations

from fastapi import Depends
from pymongo.database import Database

from api.school.application.class_service import ClassService
from api.school.application.term_service import TermService
from api.school.infrastructure.class_repository import ClassRepository
from api.school.infrastructure.school_repository import (
    DepartmentRepository,
    LearningAreaRepository,
    SchoolRepository,
    SectionRepository,
)
from api.school.infrastructure.student_repository import EnrollmentRepository, StudentRepository
from api.school.infrastructure.term_repository import TermRepository
from api.shared.infrastructure.mongo import get_db
from api.shared.interface.dependencies import repository


def get_class_service(db: Database = Depends(get_db)) -> ClassService:
    return ClassService(
        classes=ClassRepository(db),
        sections=SectionRepository(db),
        learning_areas=LearningAreaRepository(db),
        students=StudentRepository(db),
        enrollments=EnrollmentRepository(db),
        terms=TermRepository(db),
        schools=SchoolRepository(db),
    )


def get_term_service(db: Database = Depends(get_db)) -> TermService:
    return TermService(
        terms=TermRepository(db),
        schools=SchoolRepository(db),
        # Only for the per-term class count on the list; the service works
        # without it so a caller that does not need counts need not wire it.
        classes=ClassRepository(db),
    )


get_schools = repository(SchoolRepository)
get_departments = repository(DepartmentRepository)
get_learning_areas = repository(LearningAreaRepository)
get_sections = repository(SectionRepository)
get_students = repository(StudentRepository)
