"""How the certificates context's services and repositories are built for a request.

Routes depend on what these return and never construct collaborators
themselves (dependency inversion), so swapping an implementation means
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
