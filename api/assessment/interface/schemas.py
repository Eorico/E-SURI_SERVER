"""Request and response bodies for assessments and answer keys.
"""

from __future__ import annotations

import uuid
# `date` is aliased because two DTOs expose a field of that name, which
# would otherwise shadow the type in their own annotations.
from datetime import date as date_type, datetime

from pydantic import Field

from api.assessment.domain.model import AssessmentStatus, AssessmentType
from api.shared.interface.schemas import DTO, ORMDto


class AssessmentCreate(DTO):
    class_id: uuid.UUID
    type: AssessmentType
    title: str | None = Field(default=None, max_length=160)
    date: date_type | None = None


class AssessmentOut(ORMDto):
    id: uuid.UUID
    title: str
    type: AssessmentType
    class_id: uuid.UUID
    item_count: int
    test_code: str
    options: str
    date: date_type | None = None
    status: AssessmentStatus
    key_locked_at: datetime | None = None
    created_at: datetime


class AnswerKeyItem(DTO):
    item_no: int = Field(ge=1, le=100)
    correct_option: str = Field(min_length=1, max_length=1)
    competency_id: uuid.UUID | None = None


class AnswerKeyUpsert(DTO):
    answers: list[AnswerKeyItem] = Field(min_length=1, max_length=100)


class AnswerKeyOut(ORMDto):
    item_no: int
    correct_option: str
    points: int
    competency_id: uuid.UUID | None = None


class SheetRequest(DTO):
    student_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
