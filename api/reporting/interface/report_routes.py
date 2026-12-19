"""EQWART reports: the Coordinator encodes, the Administrator exports."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response

from api.assessment.domain.model import AssessmentType
from api.identity.domain.permissions import Permission
from api.identity.interface.security import Principal, Requires
from api.reporting.application.eqwart_service import EqwartService
from api.reporting.domain.model import ReportStatus
from api.reporting.interface.dependencies import get_eqwart_service
from api.reporting.interface.schemas import (
    EqwartReportOut,
    InterventionIn,
    LeastMasteredIn,
    SignatoriesIn,
)

XLSM_MEDIA_TYPE = "application/vnd.ms-excel.sheet.macroEnabled.12"

class EqwartReportRoutes:
    def __init__(self) -> None:
        self.router = APIRouter(prefix="/reports/eqwart", tags=["eqwart"])
        r = self.router
        
        r.add_api_route("",self.open_report,methods=["POST"],response_model=EqwartReportOut)
        r.add_api_route("/{report_id}/least-mastered",self.set_least_mastered,methods=["PUT"],response_model=EqwartReportOut)
        r.add_api_route("/{report_id}/intervention",self.set_intervention,methods=["PUT"],response_model=EqwartReportOut)
        r.add_api_route("/{report_id}/signatories",self.set_signatories,methods=["PUT"],response_model=EqwartReportOut)
        r.add_api_route("/{report_id}/status",self.advance_status,methods=["POST"],response_model=EqwartReportOut)
        r.add_api_route("/export", self.export_workbook,methods=["GET"],response_class=Response,summary="Download the EQWART workbook")
        
    def open_report(
        self,
        learning_area_id: uuid.UUID,
        assessment_type: AssessmentType,
        school_year: str,
        _: Principal = Depends(Requires(Permission.REPORT_MANAGE)),
        service: EqwartService = Depends(get_eqwart_service),
    ) -> EqwartReportOut:
        """Open — or reopen — the report for one learning area and cycle."""
        report = service.get_or_create(learning_area_id, assessment_type, school_year)
        return EqwartReportOut.model_validate(report)
    
    def set_least_mastered(
        self,
        report_id: uuid.UUID,
        payload: LeastMasteredIn,
        _: Principal = Depends(Requires(Permission.REPORT_MANAGE)),
        service: EqwartService = Depends(get_eqwart_service),
    ) -> EqwartReportOut:
        """Encode the competency behind one of the five weakest items."""
        service.set_least_mastered(
            report_id,
            position=payload.position,
            competency_text=payload.competency_text,
            competency_id=payload.competency_id,
        )
        return EqwartReportOut.model_validate(service.get_report(report_id))

    def set_intervention(
        self,
        report_id: uuid.UUID,
        payload: InterventionIn,
        _: Principal = Depends(Requires(Permission.REPORT_MANAGE)),
        service: EqwartService = Depends(get_eqwart_service),
    ) -> EqwartReportOut:
        report = service.set_intervention(
            report_id, activities=payload.activities, mode=payload.mode, other=payload.other
        )
        return EqwartReportOut.model_validate(report)

    def set_signatories(
        self,
        report_id: uuid.UUID,
        payload: SignatoriesIn,
        _: Principal = Depends(Requires(Permission.REPORT_MANAGE)),
        service: EqwartService = Depends(get_eqwart_service),
    ) -> EqwartReportOut:
        report = service.set_signatories(
            report_id,
            key_teacher_name=payload.key_teacher_name,
            reviewed_by_name=payload.reviewed_by_name,
            approved_by_name=payload.approved_by_name,
        )
        return EqwartReportOut.model_validate(report)

    def advance_status(
        self,
        report_id: uuid.UUID,
        status: ReportStatus,
        _: Principal = Depends(Requires(Permission.REPORT_MANAGE)),
        service: EqwartService = Depends(get_eqwart_service),
    ) -> EqwartReportOut:
        return EqwartReportOut.model_validate(service.advance_status(report_id, status))
    
    def export_workbook(
        self,
        school_year: str,
        _: Principal = Depends(Requires(Permission.EQWART_EXPORT)),
        service: EqwartService = Depends(get_eqwart_service),
    ) -> Response:
        """Fill the school's template and return it, formulas intact."""
        workbook = service.export_school_year(school_year)
        filename = f"EQWART-{school_year}.xlsm"
        return Response(
            content=workbook,
            media_type=XLSM_MEDIA_TYPE,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

router = EqwartReportRoutes().router