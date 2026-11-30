"""An assessment, its answer key and the personalised sheets printed for it.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime

from pydantic import Field, field_validator

from api.school.domain.model import Class
from api.shared.domain.model import EmbeddedDoc, TimestampedDoc, as_date, unique_by


class AssessmentType(str, enum.Enum):
    pre = "pre"
    st1 = "st1"
    st2 = "st2"
    term = "term"
    post = "post"


class AssessmentStatus(str, enum.Enum):
    draft = "draft"
    scheduled = "scheduled"
    in_progress = "in_progress"
    completed = "completed"


#: Item count is fixed by assessment type and is never entered by hand.
ITEM_COUNT_BY_TYPE: dict[AssessmentType, int] = {
    AssessmentType.pre: 60,
    AssessmentType.st1: 30,
    AssessmentType.st2: 30,
    AssessmentType.term: 60,
    AssessmentType.post: 60,
}


ASSESSMENT_LABELS: dict[AssessmentType, str] = {
    AssessmentType.pre: "Pre-Test",
    AssessmentType.st1: "Summative Test 1",
    AssessmentType.st2: "Summative Test 2",
    AssessmentType.term: "End Term Examination",
    AssessmentType.post: "Post-Test",
}


#: The printed sheets carry five bubbles per item.
ANSWER_OPTIONS: tuple[str, ...] = ("A", "B", "C", "D", "E")


#: `Assessment` has a field called `date`, which shadows the imported type
#: inside that class body - with deferred annotations, Pydantic resolves
#: `date | None` against the class namespace and finds the field. The alias is
#: the same type under a name nothing shadows.
DateOnly = date


class Competency(TimestampedDoc):
    learning_area_id: uuid.UUID
    code: str
    description: str


class AnswerKey(EmbeddedDoc):
    """One item's correct option, embedded in its assessment.

    Embedded because a key is never read without the assessment it belongs to,
    and is replaced wholesale when a teacher edits it. Sixty items is a tiny
    array; as a table it was sixty rows and a join on every scan.
    """

    item_no: int = Field(ge=1)
    correct_option: str
    points: int = 1
    competency_id: uuid.UUID | None = None

    #: Routing only, never stored - the parent document already says which
    #: assessment this belongs to. It is kept because the services construct
    #: these objects with it (AnswerKey(assessment_id=..., ...)) and the repository uses
    #: it to find the document to write into.
    assessment_id: uuid.UUID | None = Field(default=None, exclude=True)


class Assessment(TimestampedDoc):
    title: str
    type: AssessmentType
    class_id: uuid.UUID
    #: Fixed by type: 30 for summative, 60 for pre/post/term.
    item_count: int = Field(gt=0)
    #: Printed on the sheet and read back when scanning.
    test_code: str
    options: str = "ABCDE"
    date: DateOnly | None = None
    status: AssessmentStatus = AssessmentStatus.draft
    #: Set the first time a sheet is scanned; the key is immutable from then on.
    key_locked_at: datetime | None = None
    created_by: uuid.UUID | None = None

    answer_keys: list[AnswerKey] = Field(default_factory=list)

    #: Hydration slot.
    class_: Class | None = Field(default=None, exclude=True)

    _narrow_date = field_validator("date", mode="before")(as_date)

    @field_validator("answer_keys")
    @classmethod
    def _one_key_per_item(cls, value):
        return unique_by(value, "item_no", "answer key item number")

    @property
    def possible_points(self) -> int:
        """One point per item."""
        return self.item_count


class AnswerSheet(TimestampedDoc):
    """A generated, personalised sheet ready to print."""

    assessment_id: uuid.UUID
    student_id: uuid.UUID
    sheet_code: str
    pdf_path: str | None = None
