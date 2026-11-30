"""Dependency wiring.

Every service is built here from repositories, so routes depend on an
abstraction and never construct their own collaborators (DIP). Swapping a
component — an in-memory object store for tests, a different scanner — means
changing one provider.
"""

from __future__ import annotations

from fastapi import Depends
from pymongo.database import Database

from api.assessment.application.assessment_service import AssessmentService
from api.assessment.infrastructure.assessment_repository import (
    AnswerKeyRepository,
    AnswerSheetRepository,
    AssessmentRepository,
)
from api.school.infrastructure.class_repository import ClassRepository
from api.shared.infrastructure.mongo import get_db


def get_assessment_service(db: Database = Depends(get_db)) -> AssessmentService:
    return AssessmentService(
        assessments=AssessmentRepository(db),
        answer_keys=AnswerKeyRepository(db),
        classes=ClassRepository(db),
    )


def get_answer_sheets(db: Database = Depends(get_db)) -> AnswerSheetRepository:
    return AnswerSheetRepository(db)
