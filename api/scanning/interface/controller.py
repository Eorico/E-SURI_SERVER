"""Controllers for the teacher workspace.

Controllers do HTTP only: they take validated DTOs, call one service, and map
the result back to a response DTO. No business rule lives here.
"""

from __future__ import annotations

import uuid

from api.assessment.application.assessment_service import AssessmentService
from api.identity.interface.security import Principal
from api.scanning.application.scan_service import ScanService, ScoredPaper
from api.scanning.interface.schemas import (
    ResolveFlagsRequest,
    ResponseOut,
    ScanResultOut,
    SubmissionOut,
)
from api.school.application.class_service import ClassService
from api.school.interface.schemas import StudentOut


class ScanController:
    def __init__(self, service: ScanService, assessments: AssessmentService, classes: ClassService):
        self.service = service
        self.assessments = assessments
        self.classes = classes

    def scan(
        self,
        principal: Principal,
        assessment_id: uuid.UUID,
        data: bytes,
        content_type: str,
    ) -> ScanResultOut:
        assessment = self.assessments.get(assessment_id)
        record = self.classes.get_for(principal, assessment.class_id)
        self.classes.assert_can_edit(principal, record)

        result = self.service.process(
            assessment_id=assessment_id,
            image_bytes=data,
            scanned_by=principal.id,
            content_type=content_type,
        )
        return self._to_dto(result)

    def resolve(
        self, principal: Principal, submission_id: uuid.UUID, payload: ResolveFlagsRequest
    ) -> ScanResultOut:
        result = self.service.resolve_flagged(
            submission_id=submission_id,
            decisions={k: (v.upper() if v else None) for k, v in payload.decisions.items()},
            resolved_by=principal.id,
        )
        return self._to_dto(result)

    def approve(self, principal: Principal, submission_id: uuid.UUID) -> SubmissionOut:
        return SubmissionOut.model_validate(self.service.approve(submission_id, principal.id))

    @staticmethod
    def _to_dto(result: ScoredPaper) -> ScanResultOut:
        return ScanResultOut(
            submission=SubmissionOut.model_validate(result.submission),
            student=StudentOut.model_validate(result.student),
            score=result.score,
            possible=result.possible,
            percent=result.percent,
            flagged_items=result.flagged_items,
            responses=[ResponseOut.model_validate(r) for r in result.responses],
        )
