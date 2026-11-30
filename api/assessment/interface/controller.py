"""Controllers for the teacher workspace.

Controllers do HTTP only: they take validated DTOs, call one service, and map
the result back to a response DTO. No business rule lives here.
"""

from __future__ import annotations

import uuid

from api.assessment.application.assessment_service import AssessmentService
from api.assessment.domain.model import AssessmentType
from api.assessment.interface.schemas import (
    AnswerKeyOut,
    AnswerKeyUpsert,
    AssessmentCreate,
    AssessmentOut,
)
from api.identity.interface.security import Principal
from api.school.application.class_service import ClassService


class AssessmentController:
    def __init__(self, service: AssessmentService, classes: ClassService):
        self.service = service
        self.classes = classes

    def list_for_class(self, principal: Principal, class_id: uuid.UUID) -> list[AssessmentOut]:
        self.classes.get_for(principal, class_id)
        return [AssessmentOut.model_validate(a) for a in self.service.list_for_class(class_id)]

    def get(self, principal: Principal, assessment_id: uuid.UUID) -> AssessmentOut:
        assessment = self.service.get(assessment_id)
        self.classes.get_for(principal, assessment.class_id)
        return AssessmentOut.model_validate(assessment)

    def create(self, principal: Principal, payload: AssessmentCreate) -> AssessmentOut:
        record = self.classes.get_for(principal, payload.class_id)
        self.classes.assert_can_edit(principal, record)
        assessment = self.service.create(
            class_id=payload.class_id,
            assessment_type=AssessmentType(payload.type),
            title=payload.title,
            date=payload.date,
            created_by=principal.id,
        )
        return AssessmentOut.model_validate(assessment)

    def get_answer_key(self, principal: Principal, assessment_id: uuid.UUID) -> list[AnswerKeyOut]:
        assessment = self.service.get(assessment_id)
        self.classes.get_for(principal, assessment.class_id)
        return [AnswerKeyOut.model_validate(k) for k in self.service.get_answer_key(assessment_id)]

    def set_answer_key(
        self, principal: Principal, assessment_id: uuid.UUID, payload: AnswerKeyUpsert
    ) -> list[AnswerKeyOut]:
        assessment = self.service.get(assessment_id)
        record = self.classes.get_for(principal, assessment.class_id)
        self.classes.assert_can_edit(principal, record)

        answers = {item.item_no: item.correct_option.upper() for item in payload.answers}
        return [
            AnswerKeyOut.model_validate(k)
            for k in self.service.set_answer_key(assessment_id, answers)
        ]
