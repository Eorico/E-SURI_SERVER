"""Request and response bodies for item analysis, EQWART reports and templates.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import Field

from api.assessment.domain.model import AssessmentType
from api.reporting.domain.model import (
    InstructionalAssistance,
    InterventionActivity,
    InterventionMode,
    MappingSource,
    MasteryLevel,
    ReportStatus,
    TemplateStatus,
)
from api.shared.interface.schemas import DTO, ORMDto


class ItemAnalysisOut(ORMDto):
    item_no: int
    correct_count: int
    attempted_count: int
    percent_correct: float | None = None
    rank: int | None = None
    discrimination_index: float | None = None
    mastery_level: MasteryLevel | None = None
    instructional_assistance: InstructionalAssistance | None = None
    distribution: dict[str, int] | None = None


class ScoreSummaryOut(ORMDto):
    paper_count: int
    item_count: int
    possible_points: int
    minimum: int
    maximum: int
    mean: float
    median: float
    stdev: float
    mps: float
    at_or_above_75: int
    below_75: int
    band_counts: dict[str, int]


class LeastMasteredIn(DTO):
    position: int = Field(ge=1, le=5)
    competency_text: str = Field(min_length=3, max_length=1000)
    competency_id: uuid.UUID | None = None


class LeastMasteredOut(ORMDto):
    position: int
    rank_value: int | None = None
    item_no: int | None = None
    competency_text: str | None = None
    competency_id: uuid.UUID | None = None


class InterventionIn(DTO):
    activities: list[InterventionActivity] = Field(min_length=1, max_length=6)
    mode: InterventionMode
    other: str | None = Field(default=None, max_length=500)


class EqwartReportOut(ORMDto):
    id: uuid.UUID
    learning_area_id: uuid.UUID
    assessment_type: AssessmentType
    school_year: str
    status: ReportStatus
    key_teacher_name: str | None = None
    reviewed_by_name: str | None = None
    approved_by_name: str | None = None
    intervention_activities: list[str] | None = None
    intervention_mode: InterventionMode | None = None
    intervention_other: str | None = None
    least_mastered: list[LeastMasteredOut] = []


class SignatoriesIn(DTO):
    key_teacher_name: str | None = Field(default=None, max_length=160)
    reviewed_by_name: str | None = Field(default=None, max_length=160)
    approved_by_name: str | None = Field(default=None, max_length=160)


class ReportTemplateOut(ORMDto):
    id: uuid.UUID
    name: str
    original_filename: str
    school_year: str
    grade_level: int
    status: TemplateStatus
    mapping_source: MappingSource
    mapping_confidence: float
    dry_run_passed: bool
    mapping_notes: list[str] | None = None
    activated_at: datetime | None = None
    created_at: datetime


class ReportTemplateDetail(ReportTemplateOut):
    #: The full detected mapping, for review before activation.
    mapping: dict | None = None


class TemplateDryRunOut(ORMDto):
    passed: bool
    problems: list[str]
    sheets_checked: int


class MappingOverrideIn(DTO):
    mapping: dict
