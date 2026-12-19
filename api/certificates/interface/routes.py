"""Certificates: eligibility is visible to teachers, release is admin-only."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends

from api.certificates.application.certificate_service import CertificateService
from api.certificates.interface.dependencies import get_certificate_service
from api.certificates.interface.schemas import (
    CertificateEligibility,
    CertificateOut,
    ReleaseCertificatesRequest,
)
from api.identity.domain.permissions import Permission
from api.identity.interface.security import Principal, Requires
from api.school.application.class_service import ClassService
from api.school.interface.dependencies import get_class_service
from api.shared.infrastructure.audit_repository import AuditRepository
from api.shared.interface.dependencies import get_audit

# Certificate Routes
class CertificateRoutes:
    def __init__(self) -> None:
        self.router = APIRouter(prefix="/classes/{class_id}/certificates", tags=["certificates"])
        r = self.router
        
        r.add_api_route(
            "/eligibility", self.eligibility,
            methods=["GET"],response_model=list[CertificateEligibility]
        )
        
        r.add_api_route(
            "", self.list_certificates, methods=["GET"],response_model=list[CertificateOut]
        )
        
        r.add_api_route(
            "/release", self.release, methods=["POST"],response_model=list[CertificateOut]
        )
        
    def eligibility(
        self,
        class_id: uuid.UUID,
        principal: Principal = Depends(Requires(Permission.CERTIFICATE_READ)),
        service: CertificateService = Depends(get_certificate_service),
        classes: ClassService = Depends(get_class_service),
    ) -> list[CertificateEligibility]:
        """Who qualifies for Completion, and what the rest are still missing."""
        classes.get_for(principal, class_id)
        return [
            CertificateEligibility(
                student_id=entry.student.id,
                student_name=entry.student.full_name,
                eligible_type=entry.eligible_type,
                approved_types=sorted(entry.approved_types, key=lambda t: t.value),
                missing_types=sorted(entry.missing_types, key=lambda t: t.value),
            )
            for entry in service.eligibility_for_class(class_id)
        ]

    def list_certificates(
        self,
        class_id: uuid.UUID,
        principal: Principal = Depends(Requires(Permission.CERTIFICATE_READ)),
        service: CertificateService = Depends(get_certificate_service),
        classes: ClassService = Depends(get_class_service),
    ) -> list[CertificateOut]:
        classes.get_for(principal, class_id)
        return [CertificateOut.model_validate(c) for c in service.certificates.for_class(class_id)]

    def release(
        self,
        class_id: uuid.UUID,
        payload: ReleaseCertificatesRequest,
        principal: Principal = Depends(Requires(Permission.CERTIFICATE_RELEASE)),
        service: CertificateService = Depends(get_certificate_service),
        audit: AuditRepository = Depends(get_audit),
    ) -> list[CertificateOut]:
        """Administrator action, so it is recorded in the audit trail."""
        released = service.release_for_class(
            class_id=class_id, issued_by=principal.id, student_ids=payload.student_ids
        )
        audit.record(
            actor_id=principal.id,
            action="certificates.release",
            entity_type="class",
            entity_id=class_id,
            metadata={"count": len(released)},
        )
        return [CertificateOut.model_validate(c) for c in released]

router = CertificateRoutes().router