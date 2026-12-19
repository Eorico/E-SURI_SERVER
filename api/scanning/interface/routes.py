"""Scanning answer sheets and reviewing what the scanner flagged."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, UploadFile

from api.assessment.application.assessment_service import AssessmentService
from api.assessment.interface.dependencies import get_assessment_service
from api.identity.domain.permissions import Permission
from api.identity.interface.security import Principal, Requires
from api.scanning.application.scan_service import ScanService
from api.scanning.infrastructure.submission_repository import SubmissionRepository
from api.scanning.interface.controller import ScanController
from api.scanning.interface.dependencies import get_scan_service, get_submissions
from api.scanning.interface.schemas import (
    ResolveFlagsRequest,
    ResponseOut,
    ScanResultOut,
    SubmissionOut,
)
from api.school.application.class_service import ClassService
from api.school.interface.dependencies import get_class_service
from api.shared.domain.errors import ValidationError
from api.shared.infrastructure.config import settings


def controller(
    service: ScanService = Depends(get_scan_service),
    assessments: AssessmentService = Depends(get_assessment_service),
    classes: ClassService = Depends(get_class_service),
) -> ScanController:
    return ScanController(service, assessments, classes)


class ScanRoutes:
    def __init__(self) -> None:
        self.router = APIRouter(tags=["scanning"])
        r = self.router

        r.add_api_route(
            "/assessments/{assessment_id}/scan", self.scan,
            methods=["POST"], response_model=ScanResultOut,
        )
        r.add_api_route(
            "/assessments/{assessment_id}/submissions", self.list_submissions,
            methods=["GET"], response_model=list[SubmissionOut],
        )
        r.add_api_route(
            "/submissions/{submission_id}/responses", self.responses,
            methods=["GET"], response_model=list[ResponseOut],
        )
        r.add_api_route(
            "/submissions/{submission_id}/resolve", self.resolve,
            methods=["POST"], response_model=ScanResultOut,
        )
        r.add_api_route(
            "/submissions/{submission_id}/approve", self.approve,
            methods=["POST"], response_model=SubmissionOut,
        )

    async def scan(
        self,
        assessment_id: uuid.UUID,
        image: UploadFile = File(..., description="Photo of the answer sheet"),
        principal: Principal = Depends(Requires(Permission.SCAN_MANAGE)),
        ctrl: ScanController = Depends(controller),
    ) -> ScanResultOut:
        """Read one sheet and score it immediately.

        The body cap is enforced by middleware; this reads at most one byte beyond
        the limit so a lying Content-Length cannot be used to exhaust memory.
        """
        data = await image.read(settings.MAX_UPLOAD_BYTES + 1)
        if len(data) > settings.MAX_UPLOAD_BYTES:
            raise ValidationError(
                f"That image is larger than {settings.MAX_UPLOAD_BYTES // (1024 * 1024)}MB."
            )
        return ctrl.scan(principal, assessment_id, data, image.content_type or "image/jpeg")

    def list_submissions(
        self,
        assessment_id: uuid.UUID,
        principal: Principal = Depends(Requires(Permission.SCAN_MANAGE)),
        assessments: AssessmentService = Depends(get_assessment_service),
        classes: ClassService = Depends(get_class_service),
        submissions: SubmissionRepository = Depends(get_submissions),
    ) -> list[SubmissionOut]:
        assessment = assessments.get(assessment_id)
        classes.get_for(principal, assessment.class_id)
        return [SubmissionOut.model_validate(s) for s in submissions.for_assessment(assessment_id)]

    def responses(
        self,
        submission_id: uuid.UUID,
        principal: Principal = Depends(Requires(Permission.SCAN_MANAGE)),
        assessments: AssessmentService = Depends(get_assessment_service),
        classes: ClassService = Depends(get_class_service),
        submissions: SubmissionRepository = Depends(get_submissions),
    ) -> list[ResponseOut]:
        submission = submissions.with_responses(submission_id)
        if submission is None:
            raise ValidationError("That submission does not exist.")
        assessment = assessments.get(submission.assessment_id)
        classes.get_for(principal, assessment.class_id)
        return [ResponseOut.model_validate(r) for r in sorted(submission.responses, key=lambda r: r.item_no)]

    def resolve(
        self,
        submission_id: uuid.UUID,
        payload: ResolveFlagsRequest,
        principal: Principal = Depends(Requires(Permission.SCAN_MANAGE)),
        ctrl: ScanController = Depends(controller),
    ) -> ScanResultOut:
        """Record the teacher's ruling on each flagged item and re-score."""
        return ctrl.resolve(principal, submission_id, payload)

    def approve(
        self,
        submission_id: uuid.UUID,
        principal: Principal = Depends(Requires(Permission.SCAN_MANAGE)),
        ctrl: ScanController = Depends(controller),
    ) -> SubmissionOut:
        return ctrl.approve(principal, submission_id)


router = ScanRoutes().router