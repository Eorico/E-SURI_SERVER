"""Terms — the assessment cycle.

Reading the list needs nothing but a session. Every workspace names the term
it is showing, including a school head's - who holds no teaching permission at
all, so gating this on CLASS_READ left them looking at a workspace that said
"No term open" while a term was open. The school calendar is not class data.

Opening, closing and reopening need TERM_MANAGE, which only the assessment
coordinator holds.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status

from api.identity.domain.permissions import Permission
from api.identity.interface.security import Principal, Requires, get_principal
from api.school.application.term_service import TermService
from api.school.interface.dependencies import get_term_service
from api.school.interface.schemas import SchoolYearPreview, TermCreate, TermOut
from api.shared.infrastructure.audit_repository import AuditRepository
from api.shared.interface.dependencies import get_audit


class TermRoutes:
    def __init__(self) -> None:
        self.router = APIRouter(prefix="/terms", tags=["terms"])
        r = self.router

        # Order matters: "/active" and "/preview-year" must be registered
        # before "/{term_id}", or "active" would be read as a term id.
        r.add_api_route("", self.list_terms, methods=["GET"], response_model=list[TermOut])
        r.add_api_route("/active", self.active_term, methods=["GET"], response_model=TermOut | None)
        r.add_api_route("/preview-year", self.preview_year, methods=["GET"], response_model=SchoolYearPreview)
        r.add_api_route(
            "", self.open_term,
            methods=["POST"], response_model=TermOut, status_code=status.HTTP_201_CREATED,
        )
        r.add_api_route("/{term_id}/close", self.close_term, methods=["POST"], response_model=TermOut)
        r.add_api_route("/{term_id}/reopen", self.reopen_term, methods=["POST"], response_model=TermOut)
        r.add_api_route("/{term_id}", self.get_term, methods=["GET"], response_model=TermOut)

    @staticmethod
    def _with_counts(service: TermService, terms: list) -> list[TermOut]:
        """Attach each term's class count in one query rather than one per row."""
        counts = service.class_counts([term.id for term in terms])
        out: list[TermOut] = []
        for term in terms:
            dto = TermOut.model_validate(term)
            dto.class_count = counts.get(term.id, 0)
            out.append(dto)
        return out

    def list_terms(
        self,
        _: Principal = Depends(get_principal),
        service: TermService = Depends(get_term_service),
    ) -> list[TermOut]:
        """Every term, newest first - the current cycle and the history behind it."""
        return self._with_counts(service, service.list())

    def active_term(
        self,
        _: Principal = Depends(get_principal),
        service: TermService = Depends(get_term_service),
    ) -> TermOut | None:
        """The open term, or null before the first one is opened."""
        term = service.active()
        if term is None:
            return None
        return self._with_counts(service, [term])[0]

    def preview_year(
        self,
        year: str = Query(..., min_length=1, max_length=16),
        _: Principal = Depends(Requires(Permission.TERM_MANAGE)),
        service: TermService = Depends(get_term_service),
    ) -> SchoolYearPreview:
        """What "2026" will be stored as, so the form can show it as it is typed.

        The derivation lives on the server because it is the server that stores
        the result; a copy in the browser would be a second rule to keep in step.
        """
        return SchoolYearPreview(school_year=service.preview_school_year(year))

    def open_term(
        self,
        payload: TermCreate,
        principal: Principal = Depends(Requires(Permission.TERM_MANAGE)),
        service: TermService = Depends(get_term_service),
        audit: AuditRepository = Depends(get_audit),
    ) -> TermOut:
        """Open a term. Whichever one was open is closed in the same call."""
        term = service.open_term(
            school_year=payload.school_year, term_no=payload.term_no, opened_by=principal.id
        )
        audit.record(
            actor_id=principal.id,
            action="term.open",
            entity_type="term",
            entity_id=term.id,
            metadata={"school_year": term.school_year, "term_no": term.term_no},
        )
        return self._with_counts(service, [term])[0]

    def close_term(
        self,
        term_id: uuid.UUID,
        principal: Principal = Depends(Requires(Permission.TERM_MANAGE)),
        service: TermService = Depends(get_term_service),
        audit: AuditRepository = Depends(get_audit),
    ) -> TermOut:
        term = service.close_term(term_id=term_id, closed_by=principal.id)
        audit.record(
            actor_id=principal.id, action="term.close", entity_type="term", entity_id=term.id
        )
        return self._with_counts(service, [term])[0]

    def reopen_term(
        self,
        term_id: uuid.UUID,
        principal: Principal = Depends(Requires(Permission.TERM_MANAGE)),
        service: TermService = Depends(get_term_service),
        audit: AuditRepository = Depends(get_audit),
    ) -> TermOut:
        """Undo a close - a term ended a day early with a section still unscanned."""
        term = service.reopen_term(term_id=term_id, reopened_by=principal.id)
        audit.record(
            actor_id=principal.id, action="term.reopen", entity_type="term", entity_id=term.id
        )
        return self._with_counts(service, [term])[0]

    def get_term(
        self,
        term_id: uuid.UUID,
        _: Principal = Depends(get_principal),
        service: TermService = Depends(get_term_service),
    ) -> TermOut:
        return self._with_counts(service, [service.get(term_id)])[0]


router = TermRoutes().router

__all__ = ["router"]