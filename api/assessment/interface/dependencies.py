"""How the assessment context's services and repositories are built for a request.

Routes depend on what these return and never construct collaborators
themselves (dependency inversion), so swapping an implementation means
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
from api.shared.interface.dependencies import repository


def get_assessment_service(db: Database = Depends(get_db)) -> AssessmentService:
    return AssessmentService(
        assessments=AssessmentRepository(db),
        answer_keys=AnswerKeyRepository(db),
        classes=ClassRepository(db),
    )


get_answer_sheets = repository(AnswerSheetRepository)
