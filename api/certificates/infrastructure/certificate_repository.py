"""Certificate persistence.
"""

from __future__ import annotations

import uuid

from api.certificates.domain.model import Certificate, CertificateStatus
from api.shared.infrastructure.repository import MongoRepository


class CertificateRepository(MongoRepository[Certificate]):
    model = Certificate

    def for_class(self, class_id: uuid.UUID) -> list[Certificate]:
        return self.list(class_id=class_id)

    def for_student(self, student_id: uuid.UUID, class_id: uuid.UUID) -> Certificate | None:
        return self.first(student_id=student_id, class_id=class_id)

    def released_for_class(self, class_id: uuid.UUID) -> list[Certificate]:
        return self.list(class_id=class_id, status=CertificateStatus.released)
