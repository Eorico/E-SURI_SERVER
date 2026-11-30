"""Request and response bodies for scanning and reviewing answer sheets.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import Field, field_validator

from api.scanning.domain.model import SubmissionStatus
from api.school.interface.schemas import StudentOut
from api.shared.interface.schemas import DTO, ORMDto


class ResponseOut(ORMDto):
    item_no: int
    marked_option: str | None = None
    detected_option: str | None = None
    is_correct: bool
    flag: str


class SubmissionOut(ORMDto):
    id: uuid.UUID
    assessment_id: uuid.UUID
    student_id: uuid.UUID
    score: int | None = None
    status: SubmissionStatus
    flagged_count: int
    scanned_at: datetime | None = None


class ScanResultOut(ORMDto):
    submission: SubmissionOut
    student: StudentOut
    score: int
    possible: int
    percent: float
    flagged_items: list[int]
    responses: list[ResponseOut]


class ResolveFlagsRequest(DTO):
    #: item number -> chosen option, or null to keep it blank.
    decisions: dict[int, str | None] = Field(min_length=1, max_length=100)

    @field_validator("decisions")
    @classmethod
    def _options(cls, value: dict[int, str | None]) -> dict[int, str | None]:
        for item_no, choice in value.items():
            if item_no < 1 or item_no > 100:
                raise ValueError(f"Item {item_no} is out of range")
            if choice is not None and (len(choice) != 1 or not choice.isalpha()):
                raise ValueError(f"Item {item_no}: expected a single letter or null")
        return value
