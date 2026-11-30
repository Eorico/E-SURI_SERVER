"""Controllers for the teacher workspace.

Controllers do HTTP only: they take validated DTOs, call one service, and map
the result back to a response DTO. No business rule lives here.
"""

from __future__ import annotations

import uuid

from api.assessment.application.assessment_service import AssessmentService
from api.identity.interface.security import Principal
from api.reporting.application.analysis_service import AnalysisService
from api.reporting.interface.schemas import ItemAnalysisOut, ScoreSummaryOut
from api.school.application.class_service import ClassService


class AnalysisController:
    def __init__(
        self, service: AnalysisService, assessments: AssessmentService, classes: ClassService
    ):
        self.service = service
        self.assessments = assessments
        self.classes = classes

    def items(self, principal: Principal, assessment_id: uuid.UUID) -> list[ItemAnalysisOut]:
        self._authorise(principal, assessment_id)
        rows = self.service.recompute(assessment_id)
        return [ItemAnalysisOut.model_validate(row) for row in rows]

    def summary(self, principal: Principal, assessment_id: uuid.UUID) -> ScoreSummaryOut:
        self._authorise(principal, assessment_id)
        summary = self.service.summary(assessment_id)
        return ScoreSummaryOut(
            paper_count=summary.paper_count,
            item_count=summary.item_count,
            possible_points=summary.possible_points,
            minimum=summary.minimum,
            maximum=summary.maximum,
            mean=summary.mean,
            median=summary.median,
            stdev=summary.stdev,
            mps=summary.mps,
            at_or_above_75=summary.at_or_above_75,
            below_75=summary.below_75,
            band_counts={level.value: count for level, count in summary.band_counts.items()},
        )

    def least_mastered(self, principal: Principal, assessment_id: uuid.UUID) -> list[ItemAnalysisOut]:
        self._authorise(principal, assessment_id)
        return [
            ItemAnalysisOut.model_validate(row)
            for row in self.service.least_mastered(assessment_id)
        ]

    def _authorise(self, principal: Principal, assessment_id: uuid.UUID) -> None:
        assessment = self.assessments.get(assessment_id)
        self.classes.get_for(principal, assessment.class_id)
