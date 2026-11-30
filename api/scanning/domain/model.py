"""A scanned answer sheet: the submission and the answer read for each item.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from pydantic import Field, field_validator

from api.assessment.domain.model import Assessment
from api.school.domain.model import Student
from api.shared.domain.model import EmbeddedDoc, TimestampedDoc, unique_by


class SubmissionStatus(str, enum.Enum):
    missing = "missing"
    review = "review"
    approved = "approved"


class ResponseFlag(str, enum.Enum):
    none = "none"
    blank = "blank"
    multiple = "multiple"


class Response(EmbeddedDoc):
    """One item's answer, embedded in its submission.

    This is the embed that matters most. As a table it was one row per item per
    learner - 60 items across 70 examinees is 4,200 rows for a single section's
    exam - and every score, every item analysis and every report had to join
    them back together. They are only ever read as "this submission's answers",
    which is exactly what an embedded array is for.
    """

    item_no: int = Field(ge=1)
    #: None when blank; several letters when the learner shaded more than one.
    marked_option: str | None = None
    is_correct: bool = False
    flag: ResponseFlag = ResponseFlag.none
    #: Kept when a teacher overrides the scan, so the original stays auditable.
    detected_option: str | None = None

    #: Routing only, never stored - the parent document already says which
    #: submission this belongs to. It is kept because the services construct
    #: these objects with it (Response(submission_id=..., ...)) and the repository uses
    #: it to find the document to write into.
    submission_id: uuid.UUID | None = Field(default=None, exclude=True)


class Submission(TimestampedDoc):
    assessment_id: uuid.UUID
    student_id: uuid.UUID
    #: Storage paths, never public URLs - the API signs them on read.
    image_path: str | None = None
    name_strip_path: str | None = None
    score: int | None = None
    status: SubmissionStatus = SubmissionStatus.missing
    flagged_count: int = 0
    scanned_at: datetime | None = None
    scanned_by: uuid.UUID | None = None
    approved_at: datetime | None = None
    approved_by: uuid.UUID | None = None

    responses: list[Response] = Field(default_factory=list)

    #: Hydration slots.
    student: Student | None = Field(default=None, exclude=True)
    assessment: Assessment | None = Field(default=None, exclude=True)

    @field_validator("responses")
    @classmethod
    def _one_response_per_item(cls, value):
        return unique_by(value, "item_no", "response item number")
