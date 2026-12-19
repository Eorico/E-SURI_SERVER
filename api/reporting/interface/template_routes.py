"""Report templates — administrator only.

DepEd reissues the item-analysis workbook most years. An administrator uploads
the new one here; the server reads its structure, works out where every value
belongs, and proves the mapping by filling a copy with synthetic data before it
can go live. Nothing but the administrator role can reach any of this.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, UploadFile, status

from api.identity.domain.permissions import Permission
from api.identity.interface.security import Principal, Requires
from api.reporting.application.template_service import TemplateService
from api.reporting.infrastructure.template_mapping import TemplateMapping
from api.reporting.interface.dependencies import get_template_service
from api.reporting.interface.schemas import (
    MappingOverrideIn,
    ReportTemplateDetail,
    ReportTemplateOut,
    TemplateDryRunOut,
)
from api.shared.domain.errors import ValidationError
from api.shared.infrastructure.audit_repository import AuditRepository
from api.shared.infrastructure.config import settings
from api.shared.interface.dependencies import get_audit

class TemplateRoutes:
    def __init__(self) -> None:
        self.router = APIRouter(prefix="/admin/report-templates", tags=["report templates"])
        r = self.router
        
        r.add_api_route("", self.list_templates,methods=["GET"],response_model=list[ReportTemplateOut])
        r.add_api_route("/{template_id}",self.get_template,methods=["GET"],response_model=ReportTemplateDetail)
        r.add_api_route("",self.upload_template,methods=["POST"],response_model=ReportTemplateDetail, status_code=status.HTTP_201_CREATED)
        r.add_api_route("/{template_id}/activate",self.activate,methods=["POST"],response_model=ReportTemplateOut)
        r.add_api_route("/{template_id}/archive",self.archive,methods=["POST"],response_model=ReportTemplateOut)
        r.add_api_route("/{template_id}/remap",self.remap,methods=["POST"],response_model=ReportTemplateDetail)
        r.add_api_route("/{template_id}/mapping",self.override_mapping,methods=["PUT"],response_model=ReportTemplateDetail)
        r.add_api_route("/{template_id}/dry-run",self.dry_run,methods=["POST"],response_model=TemplateDryRunOut)
        
    def list_templates(
        self,
        _: Principal = Depends(Requires(Permission.TEMPLATE_READ)),
        service: TemplateService = Depends(get_template_service),
    ) -> list[ReportTemplateOut]:
        return [ReportTemplateOut.model_validate(t) for t in service.list()]

    def get_template(
        self,
        template_id: uuid.UUID,
        _: Principal = Depends(Requires(Permission.TEMPLATE_READ)),
        service: TemplateService = Depends(get_template_service),
    ) -> ReportTemplateDetail:
        """The full mapping, so an administrator can review what was detected."""
        return ReportTemplateDetail.model_validate(service.get(template_id))

    async def upload_template(
        self,
        file: UploadFile = File(..., description="The DepEd .xlsx or .xlsm workbook"),
        school_year: str = Form(..., min_length=4, max_length=16),
        grade_level: int = Form(11, ge=7, le=12),
        name: str | None = Form(None, max_length=160),
        principal: Principal = Depends(Requires(Permission.TEMPLATE_MANAGE)),
        service: TemplateService = Depends(get_template_service),
        audit: AuditRepository = Depends(get_audit),
    ) -> ReportTemplateDetail:
        """Upload a new template.

        The workbook is mapped and dry-run immediately; the result is a draft, and
        activating it is a separate, deliberate step.
        """
        data = await file.read(settings.MAX_TEMPLATE_BYTES + 1)
        if len(data) > settings.MAX_TEMPLATE_BYTES:
            raise ValidationError(
                f"That workbook is larger than {settings.MAX_TEMPLATE_BYTES // (1024 * 1024)}MB."
            )

        template = service.upload(
            data=data,
            filename=file.filename or "template.xlsx",
            content_type=file.content_type,
            school_year=school_year,
            grade_level=grade_level,
            name=name,
            uploaded_by=principal.id,
        )
        audit.record(
            actor_id=principal.id,
            action="template.upload",
            entity_type="report_template",
            entity_id=template.id,
            metadata={
                "source": template.mapping_source.value,
                "confidence": template.mapping_confidence,
                "dry_run_passed": template.dry_run_passed,
            },
        )
        return ReportTemplateDetail.model_validate(template)

    def activate(
        self,
        template_id: uuid.UUID,
        principal: Principal = Depends(Requires(Permission.TEMPLATE_MANAGE)),
        service: TemplateService = Depends(get_template_service),
        audit: AuditRepository = Depends(get_audit),
    ) -> ReportTemplateOut:
        """Make this the template every export uses. Refused unless it dry-ran clean."""
        template = service.activate(template_id, principal.id)
        audit.record(
            actor_id=principal.id,
            action="template.activate",
            entity_type="report_template",
            entity_id=template.id,
        )
        return ReportTemplateOut.model_validate(template)

    def archive(
        self,
        template_id: uuid.UUID,
        _: Principal = Depends(Requires(Permission.TEMPLATE_MANAGE)),
        service: TemplateService = Depends(get_template_service),
    ) -> ReportTemplateOut:
        return ReportTemplateOut.model_validate(service.archive(template_id))

    def remap(
        self,
        template_id: uuid.UUID,
        _: Principal = Depends(Requires(Permission.TEMPLATE_MANAGE)),
        service: TemplateService = Depends(get_template_service),
    ) -> ReportTemplateDetail:
        """Re-read the stored workbook — useful after adding an OpenAI key."""
        return ReportTemplateDetail.model_validate(service.remap(template_id))

    def override_mapping(
        self,
        template_id: uuid.UUID,
        payload: MappingOverrideIn,
        principal: Principal = Depends(Requires(Permission.TEMPLATE_MANAGE)),
        service: TemplateService = Depends(get_template_service),
        audit: AuditRepository = Depends(get_audit),
    ) -> ReportTemplateDetail:
        """Correct a detected mapping by hand. It still has to pass the dry run."""
        mapping = TemplateMapping.from_dict(payload.mapping)
        template = service.override_mapping(template_id, mapping)
        audit.record(
            actor_id=principal.id,
            action="template.override_mapping",
            entity_type="report_template",
            entity_id=template.id,
        )
        return ReportTemplateDetail.model_validate(template)

    def dry_run(
        self,
        template_id: uuid.UUID,
        _: Principal = Depends(Requires(Permission.TEMPLATE_MANAGE)),
        service: TemplateService = Depends(get_template_service),
    ) -> TemplateDryRunOut:
        """Re-prove a stored mapping without changing anything."""
        data, mapping = service.workbook_and_mapping(template_id)
        result = service.dry_run(data, mapping)
        return TemplateDryRunOut(
            passed=result.passed, problems=result.problems, sheets_checked=result.sheets_checked
        )


router = TemplateRoutes().router