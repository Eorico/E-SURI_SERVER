"""Item analysis, the EQWART report built from it, and the DepEd templates
the report is written into.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from pydantic import Field, field_validator

from api.assessment.domain.model import AssessmentType
from api.school.domain.model import LearningArea
from api.shared.domain.errors import ConflictError
from api.shared.domain.model import EmbeddedDoc, TimestampedDoc, unique_by, utcnow


class MasteryLevel(str, enum.Enum):
    not_proficient = "Not Proficient"
    low_proficient = "Low Proficient"
    nearly_proficient = "Nearly Proficient"
    proficient = "Proficient"
    highly_proficient = "Highly Proficient"


class InstructionalAssistance(str, enum.Enum):
    reteach = "Reteach"
    remediation = "Remediation"
    intervention = "Intervention"
    enhancement = "Enhancement"
    advancement = "Advancement"


class InterventionActivity(str, enum.Enum):
    """Planned interventions — the Coordinator may pick several."""

    reteaching = "Reteaching"
    alternative_strategies = "Using alternative instructional strategies"
    task_analysis = "Task analysis"
    additional_practice = "Additional practice"
    one_on_one_tutoring = "One-on-one tutoring"
    other = "Other"


class InterventionMode(str, enum.Enum):
    """Mode of intervention — exactly one."""

    add_on = "Add-on"
    pull_out = "Pull-out"
    built_in = "Built-in"


class TemplateStatus(str, enum.Enum):
    """An uploaded report template moves draft -> active -> archived."""

    draft = "draft"
    active = "active"
    archived = "archived"
    rejected = "rejected"


class MappingSource(str, enum.Enum):
    ai = "ai"
    heuristic = "heuristic"
    manual = "manual"


class ReportStatus(str, enum.Enum):
    draft = "draft"
    submitted = "submitted"
    reviewed = "reviewed"
    approved = "approved"


#: How many least-mastered competencies the Coordinator encodes.
LEAST_MASTERED_COUNT = 5


class ItemAnalysis(TimestampedDoc):
    """Per-item statistics for one assessment.

    Its own collection rather than embedded: it is recomputed as a set, ranked
    across items, and read by the exporter without the assessment.
    """

    assessment_id: uuid.UUID
    item_no: int
    correct_count: int = 0
    attempted_count: int = 0
    percent_correct: float | None = None
    rank: int | None = None
    discrimination_index: float | None = None
    mastery_level: MasteryLevel | None = None
    instructional_assistance: InstructionalAssistance | None = None
    #: {"A": 12, "B": 3, "_": 1, "CD": 1} - option counts including blank/multiple.
    distribution: dict | None = None


class LeastMastered(EmbeddedDoc):
    """One of the five least-mastered competencies a coordinator encodes.

    Embedded: there are at most five, they are always read with the report, and
    they are ordered by `position` rather than queried on their own.
    """

    #: 1..5 - "Least Mastered Competency #1" through "#5".
    position: int = Field(ge=1, le=5)
    rank_value: int | None = None
    item_no: int | None = None
    competency_id: uuid.UUID | None = None
    #: Free text, since the template asks for "competency and course code".
    competency_text: str | None = None

    #: Routing only, never stored - the parent document already says which
    #: report this belongs to. It is kept because the services construct
    #: these objects with it (LeastMastered(report_id=..., ...)) and the repository uses
    #: it to find the document to write into.
    report_id: uuid.UUID | None = Field(default=None, exclude=True)


class EqwartReport(TimestampedDoc):
    """One EQWART sheet: a learning area for one assessment type and school year."""

    learning_area_id: uuid.UUID
    assessment_type: AssessmentType
    school_year: str
    status: ReportStatus = ReportStatus.draft

    #: Signatories, mirroring rows 101-112 of the sheet.
    key_teacher_name: str | None = None
    reviewed_by_name: str | None = None
    approved_by_name: str | None = None

    #: Planned interventions (several) and the single mode, rows 89-97.
    intervention_activities: list | None = None
    intervention_other: str | None = None
    intervention_mode: InterventionMode | None = None

    least_mastered: list[LeastMastered] = Field(default_factory=list)

    #: Hydration slot.
    learning_area: LearningArea | None = Field(default=None, exclude=True)

    @field_validator("least_mastered")
    @classmethod
    def _one_entry_per_position(cls, value):
        return unique_by(value, "position", "least-mastered position")


class ReportTemplate(TimestampedDoc):
    """A DepEd workbook an administrator uploaded, plus how to fill it.

    `mapping` is the JSON form of a `TemplateMapping`: where section names,
    examinee counts, item frequencies, raw scores, competencies, interventions
    and signatories belong. Because the exporter reads it rather than fixed cell
    addresses, a reissued template needs a new document here and no code change.
    """

    name: str
    original_filename: str
    storage_path: str
    checksum: str

    school_year: str
    grade_level: int = 11

    status: TemplateStatus = TemplateStatus.draft
    mapping: dict | None = None
    mapping_source: MappingSource = MappingSource.heuristic
    mapping_confidence: float = 0.0
    #: Problems found while mapping or dry-running, shown to the administrator.
    mapping_notes: list | None = None
    #: True once a synthetic fill proved the mapping actually writes correctly.
    dry_run_passed: bool = False

    uploaded_by: uuid.UUID | None = None
    activated_at: datetime | None = None
    activated_by: uuid.UUID | None = None

    @property
    def is_active(self) -> bool:
        return self.status is TemplateStatus.active

    def activate(self, *, by: uuid.UUID) -> None:
        """Make this the live template. Only one that proved itself may be."""
        if not self.dry_run_passed:
            raise ConflictError(
                "This template did not pass its dry run, so it cannot be activated. "
                "Review the notes, correct the workbook, and upload it again."
            )
        self.status = TemplateStatus.active
        self.activated_at = utcnow()
        self.activated_by = by

    def archive(self) -> None:
        self.status = TemplateStatus.archived
