"""Certificates of completion and participation, and what earns one.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from pydantic import Field

from api.assessment.domain.model import AssessmentType
from api.school.domain.model import Class, Student
from api.shared.domain.errors import ConflictError
from api.shared.domain.model import TimestampedDoc, utcnow


class CertificateType(str, enum.Enum):
    completion = "completion"
    participation = "participation"


class CertificateStatus(str, enum.Enum):
    pending = "pending"
    released = "released"
    revoked = "revoked"


#: A Completion certificate needs an approved submission for all of these.
REQUIRED_FOR_COMPLETION: frozenset[AssessmentType] = frozenset(AssessmentType)


class Certificate(TimestampedDoc):
    student_id: uuid.UUID
    class_id: uuid.UUID
    type: CertificateType
    status: CertificateStatus = CertificateStatus.pending
    issued_by: uuid.UUID | None = None
    issued_at: datetime | None = None
    pdf_path: str | None = None

    #: Hydration slots.
    student: Student | None = Field(default=None, exclude=True)
    class_: Class | None = Field(default=None, exclude=True)

    def release(self, kind: CertificateType, *, by: uuid.UUID) -> None:
        """Issue it - or re-issue it, if what the learner earned has changed."""
        self.type = kind
        self.status = CertificateStatus.released
        self.issued_by = by
        self.issued_at = utcnow()

    def revoke(self) -> None:
        if self.status is CertificateStatus.revoked:
            raise ConflictError("That certificate is already revoked.")
        self.status = CertificateStatus.revoked
