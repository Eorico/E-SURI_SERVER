"""Request and response bodies for certificates.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import Field

from api.assessment.domain.model import AssessmentType
from api.certificates.domain.model import CertificateStatus, CertificateType
from api.shared.interface.schemas import DTO, ORMDto


class CertificateOut(ORMDto):
    id: uuid.UUID
    student_id: uuid.UUID
    class_id: uuid.UUID
    type: CertificateType
    status: CertificateStatus
    issued_at: datetime | None = None


class CertificateEligibility(ORMDto):
    student_id: uuid.UUID
    student_name: str
    eligible_type: CertificateType
    approved_types: list[AssessmentType]
    missing_types: list[AssessmentType]


class ReleaseCertificatesRequest(DTO):
    student_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
