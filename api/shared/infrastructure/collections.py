"""Which collection each document lives in.
"""

from __future__ import annotations

from api.assessment.domain.model import AnswerSheet, Assessment, Competency
from api.certificates.domain.model import Certificate
from api.identity.domain.account import Profile
from api.identity.domain.session import EmailToken, Session
from api.reporting.domain.model import EqwartReport, ItemAnalysis, ReportTemplate
from api.scanning.domain.model import Submission
from api.school.domain.model import (
    Class,
    Department,
    Enrollment,
    LearningArea,
    School,
    Section,
    Student,
    Term,
)
from api.shared.domain.audit import AuditLog
from api.shared.domain.model import Doc


#: Collection name per document class. One place, so a repository cannot drift
#: from the index definitions in `api/shared/infrastructure/indexes.py`.
#:
#: `Profile` maps to `users`, and that is deliberate rather than a leftover.
#: The document *is* the account - it carries the password hash and the
#: confirmation state - so `users` is what the database should call it. The
#: class keeps the name `Profile` because `Principal` already distinguishes
#: `user` (the identity a token proves) from `profile` (the staff record read
#: from the database), and a request genuinely needs both.
COLLECTIONS: dict[type[Doc], str] = {
    School: "schools",
    Department: "departments",
    Term: "terms",
    LearningArea: "learning_areas",
    Section: "sections",
    Profile: "users",
    Student: "students",
    Enrollment: "enrollments",
    Class: "classes",
    Competency: "competencies",
    Assessment: "assessments",
    AnswerSheet: "answer_sheets",
    Submission: "submissions",
    ItemAnalysis: "item_analysis",
    EqwartReport: "eqwart_reports",
    ReportTemplate: "report_templates",
    Certificate: "certificates",
    AuditLog: "audit_logs",
    Session: "sessions",
    EmailToken: "email_tokens",
}
