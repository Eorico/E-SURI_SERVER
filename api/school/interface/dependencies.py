"""Dependency wiring.

Every service is built here from repositories, so routes depend on an
abstraction and never construct their own collaborators (DIP). Swapping a
component — an in-memory object store for tests, a different scanner — means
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


def get_schools(db: Database = Depends(get_db)) -> SchoolRepository:
    return SchoolRepository(db)


def get_departments(db: Database = Depends(get_db)) -> DepartmentRepository:
    return DepartmentRepository(db)


def get_learning_areas(db: Database = Depends(get_db)) -> LearningAreaRepository:
    return LearningAreaRepository(db)


def get_sections(db: Database = Depends(get_db)) -> SectionRepository:
    return SectionRepository(db)


def get_students(db: Database = Depends(get_db)) -> StudentRepository:
    return StudentRepository(db)
