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
from api.reporting.application.analysis_service import AnalysisService
from api.reporting.application.eqwart_service import EqwartService
from api.reporting.application.template_service import TemplateService
from api.reporting.infrastructure.ai_template_mapper import (
    OpenAIMapperGateway,
    TemplateMapperService,
)
from api.reporting.infrastructure.analysis_repository import (
    EqwartReportRepository,
    ItemAnalysisRepository,
    LeastMasteredRepository,
)
from api.reporting.infrastructure.template_repository import ReportTemplateRepository
from api.scanning.infrastructure.submission_repository import SubmissionRepository
from api.school.infrastructure.school_repository import LearningAreaRepository, SchoolRepository
from api.shared.infrastructure.mongo import get_db
from api.shared.interface.dependencies import get_storage


@lru_cache
def get_template_mapper() -> TemplateMapperService:
    """AI mapping when a key is configured; the heuristic analyser otherwise."""
    return TemplateMapperService(gateway=OpenAIMapperGateway())


def get_analysis_service(db: Database = Depends(get_db)) -> AnalysisService:
    return AnalysisService(
        assessments=AssessmentRepository(db),
        submissions=SubmissionRepository(db),
        answer_keys=AnswerKeyRepository(db),
        item_analysis=ItemAnalysisRepository(db),
    )


def get_eqwart_service(db: Database = Depends(get_db)) -> EqwartService:
    return EqwartService(
        reports=EqwartReportRepository(db),
        least_mastered=LeastMasteredRepository(db),
        learning_areas=LearningAreaRepository(db),
        schools=SchoolRepository(db),
        assessments=AssessmentRepository(db),
        submissions=SubmissionRepository(db),
        item_analysis=ItemAnalysisRepository(db),
        analysis=get_analysis_service(db),
        templates=get_template_service(db),
    )


def get_template_service(db: Database = Depends(get_db)) -> TemplateService:
    return TemplateService(
        templates=ReportTemplateRepository(db),
        mapper=get_template_mapper(),
        storage=get_storage(),
    )
