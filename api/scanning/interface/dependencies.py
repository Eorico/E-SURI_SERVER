"""Dependency wiring.

Every service is built here from repositories, so routes depend on an
abstraction and never construct their own collaborators (DIP). Swapping a
component — an in-memory object store for tests, a different scanner — means
changing one provider.
"""

from __future__ import annotations

from functools import lru_cache

from fastapi import Depends
from pymongo.database import Database

from api.assessment.infrastructure.assessment_repository import (
    AnswerKeyRepository,
    AssessmentRepository,
)
from api.assessment.interface.dependencies import get_assessment_service
from api.scanning.application.scan_service import ScanService
from api.scanning.infrastructure.omr_scanner import build_scanner
from api.scanning.infrastructure.submission_repository import (
    ResponseRepository,
    SubmissionRepository,
)
from api.school.infrastructure.class_repository import ClassRepository
from api.school.infrastructure.student_repository import StudentRepository
from api.shared.infrastructure.mongo import get_db
from api.shared.interface.dependencies import get_storage


@lru_cache
def get_scanner():
    """One scanner per process; it holds no per-request state."""
    return build_scanner()


def get_scan_service(db: Database = Depends(get_db)) -> ScanService:
    return ScanService(
        assessments=AssessmentRepository(db),
        assessment_service=get_assessment_service(db),
        submissions=SubmissionRepository(db),
        responses=ResponseRepository(db),
        answer_keys=AnswerKeyRepository(db),
        students=StudentRepository(db),
        classes=ClassRepository(db),
        scanner=get_scanner(),
        storage=get_storage(),
    )


def get_submissions(db: Database = Depends(get_db)) -> SubmissionRepository:
    return SubmissionRepository(db)
