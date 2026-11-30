"""Assessments, answer keys and printable answer sheets."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response, status

from api.assessment.application.assessment_service import AssessmentService
from api.assessment.domain.sheet_layout import SheetLayout
from api.assessment.infrastructure.answer_sheet_renderer import AnswerSheetRenderer, SheetSubject
from api.assessment.interface.controller import AssessmentController
from api.assessment.interface.dependencies import get_assessment_service
from api.assessment.interface.schemas import (
    AnswerKeyOut,
    AnswerKeyUpsert,
    AssessmentCreate,
    AssessmentOut,
    SheetRequest,
)
from api.identity.domain.permissions import Permission
from api.identity.interface.security import Principal, Requires
from api.school.application.class_service import ClassService
from api.school.infrastructure.student_repository import StudentRepository
from api.school.interface.dependencies import get_class_service, get_students

router = APIRouter(tags=["assessments"])


def controller(
    service: AssessmentService = Depends(get_assessment_service),
    classes: ClassService = Depends(get_class_service),
) -> AssessmentController:
    return AssessmentController(service, classes)


@router.get("/classes/{class_id}/assessments", response_model=list[AssessmentOut])
def list_for_class(
    class_id: uuid.UUID,
    principal: Principal = Depends(Requires(Permission.ASSESSMENT_READ)),
    ctrl: AssessmentController = Depends(controller),
) -> list[AssessmentOut]:
    return ctrl.list_for_class(principal, class_id)


@router.post("/assessments", response_model=AssessmentOut, status_code=status.HTTP_201_CREATED)
def create(
    payload: AssessmentCreate,
    principal: Principal = Depends(Requires(Permission.ASSESSMENT_MANAGE)),
    ctrl: AssessmentController = Depends(controller),
) -> AssessmentOut:
    return ctrl.create(principal, payload)


@router.get("/assessments/{assessment_id}", response_model=AssessmentOut)
def get(
    assessment_id: uuid.UUID,
    principal: Principal = Depends(Requires(Permission.ASSESSMENT_READ)),
    ctrl: AssessmentController = Depends(controller),
) -> AssessmentOut:
    return ctrl.get(principal, assessment_id)


@router.get("/assessments/{assessment_id}/answer-key", response_model=list[AnswerKeyOut])
def get_answer_key(
    assessment_id: uuid.UUID,
    principal: Principal = Depends(Requires(Permission.ASSESSMENT_READ)),
    ctrl: AssessmentController = Depends(controller),
) -> list[AnswerKeyOut]:
    return ctrl.get_answer_key(principal, assessment_id)


@router.put("/assessments/{assessment_id}/answer-key", response_model=list[AnswerKeyOut])
def set_answer_key(
    assessment_id: uuid.UUID,
    payload: AnswerKeyUpsert,
    principal: Principal = Depends(Requires(Permission.ASSESSMENT_MANAGE)),
    ctrl: AssessmentController = Depends(controller),
) -> list[AnswerKeyOut]:
    return ctrl.set_answer_key(principal, assessment_id, payload)


@router.post(
    "/assessments/{assessment_id}/sheets",
    summary="Generate printable answer sheets",
    response_class=Response,
)
def sheets(
    assessment_id: uuid.UUID,
    payload: SheetRequest,
    principal: Principal = Depends(Requires(Permission.ASSESSMENT_MANAGE)),
    service: AssessmentService = Depends(get_assessment_service),
    classes: ClassService = Depends(get_class_service),
    students: StudentRepository = Depends(get_students),
) -> Response:
    """One personalised, pre-filled sheet per learner, as a single PDF."""
    assessment = service.get(assessment_id)
    record = classes.get_for(principal, assessment.class_id)

    roster = classes.roster(principal, assessment.class_id)
    if payload.student_ids:
        wanted = set(payload.student_ids)
        roster = [student for student in roster if student.id in wanted]

    layout = SheetLayout.for_item_count(assessment.item_count, assessment.options)
    subjects = [
        SheetSubject(
            student_no=student.student_no,
            student_name=student.full_name,
            section_name=record.section.name,
            assessment_title=assessment.title,
            test_code=assessment.test_code,
        )
        for student in roster
    ]
    pdf = AnswerSheetRenderer(layout).render_many(subjects)

    filename = f"{assessment.test_code}-answer-sheets.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
