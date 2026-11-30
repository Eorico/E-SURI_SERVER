"""Dependency wiring.

Every service is built here from repositories, so routes depend on an
abstraction and never construct their own collaborators (DIP). Swapping a
component — an in-memory object store for tests, a different scanner — means
changing one provider.
"""

from __future__ import annotations

from fastapi import Depends
from pymongo.database import Database

from api.certificates.application.certificate_service import CertificateService
from api.certificates.infrastructure.certificate_repository import CertificateRepository
from api.scanning.infrastructure.submission_repository import SubmissionRepository
from api.school.infrastructure.class_repository import ClassRepository
from api.shared.infrastructure.mongo import get_db


def get_certificate_service(db: Database = Depends(get_db)) -> CertificateService:
    return CertificateService(
        submissions=SubmissionRepository(db),
        certificates=CertificateRepository(db),
        classes=ClassRepository(db),
    )
