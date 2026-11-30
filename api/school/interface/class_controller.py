"""Controllers for the teacher workspace.

Controllers do HTTP only: they take validated DTOs, call one service, and map
the result back to a response DTO. No business rule lives here.
"""

from __future__ import annotations

import uuid

from api.identity.interface.security import Principal
from api.school.application.class_service import ClassService
from api.school.interface.schemas import ClassCreate, ClassOut, EnrollRequest, StudentOut


class ClassController:
    def __init__(self, service: ClassService):
        self.service = service

    def list(self, principal: Principal) -> list[ClassOut]:
        return [ClassOut.model_validate(item) for item in self.service.visible_to(principal)]

    def get(self, principal: Principal, class_id: uuid.UUID) -> ClassOut:
        return ClassOut.model_validate(self.service.get_for(principal, class_id))

    def create(self, principal: Principal, payload: ClassCreate) -> ClassOut:
        record = self.service.create(
            principal,
            section_id=payload.section_id,
            learning_area_id=payload.learning_area_id,
            school_year=payload.school_year,
        )
        return ClassOut.model_validate(self.service.get_for(principal, record.id))

    def roster(self, principal: Principal, class_id: uuid.UUID) -> list[StudentOut]:
        return [StudentOut.model_validate(s) for s in self.service.roster(principal, class_id)]

    def enroll(
        self, principal: Principal, class_id: uuid.UUID, payload: EnrollRequest
    ) -> list[StudentOut]:
        self.service.enroll(principal, class_id, payload.student_ids)
        return self.roster(principal, class_id)
