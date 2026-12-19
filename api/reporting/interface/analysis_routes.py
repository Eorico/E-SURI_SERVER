"""Item analysis and assessment statistics."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends

from api.assessment.application.assessment_service import AssessmentService
from api.assessment.interface.dependencies import get_assessment_service
from api.identity.domain.permissions import Permission
from api.identity.interface.security import Principal, Requires
from api.reporting.application.analysis_service import AnalysisService
from api.reporting.interface.controller import AnalysisController
from api.reporting.interface.dependencies import get_analysis_service
from api.reporting.interface.schemas import ItemAnalysisOut, ScoreSummaryOut
from api.school.application.class_service import ClassService
from api.school.interface.dependencies import get_class_service

def controller(
    service: AnalysisService = Depends(get_analysis_service),
    assessments: AssessmentService = Depends(get_assessment_service),
    classes: ClassService = Depends(get_class_service),
) -> AnalysisController:
    return AnalysisController(service, assessments, classes)

class AnalysisRoutes:
    def __init__(self) -> None:
        self.router = APIRouter(prefix="/assessments/{assessment_id}", tags=["analysis"])
        r = self.router
        
        r.add_api_route("/item-analysis", self.item_analysis, methods=["GET"],response_model=list[ItemAnalysisOut])
        r.add_api_route("/statistics", self.statistics, methods=["GET"],response_model=ScoreSummaryOut)
        r.add_api_route("/least-mastered", self.least_mastered, methods=["GET"],response_model=list[ItemAnalysisOut])
        
    def item_analysis(
        self,
        assessment_id: uuid.UUID,
        principal: Principal = Depends(Requires(Permission.ANALYSIS_READ)),
        ctrl: AnalysisController = Depends(controller),
    ) -> list[ItemAnalysisOut]:
        """Per-item correct count, percent, rank, discrimination and mastery."""
        return ctrl.items(principal, assessment_id)

    def statistics(
        self,
        assessment_id: uuid.UUID,
        principal: Principal = Depends(Requires(Permission.ANALYSIS_READ)),
        ctrl: AnalysisController = Depends(controller),
    ) -> ScoreSummaryOut:
        """Papers, min/max, mean, median, SD, MPS and the band counts."""
        return ctrl.summary(principal, assessment_id)

    def least_mastered(
        self,
        assessment_id: uuid.UUID,
        principal: Principal = Depends(Requires(Permission.ANALYSIS_READ)),
        ctrl: AnalysisController = Depends(controller),
    ) -> list[ItemAnalysisOut]:
        """The five weakest items, which the Coordinator maps to competencies."""
        return ctrl.least_mastered(principal, assessment_id)

router = AnalysisRoutes().router