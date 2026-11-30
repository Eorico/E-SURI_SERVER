"""Router registry.

`register` is the one place that knows which routers exist, so the app factory
stays unchanged as the API grows (OCP).
"""

from __future__ import annotations

from fastapi import APIRouter, FastAPI

from api.assessment.interface import routes as assessments
from api.certificates.interface import routes as certificates
from api.identity.interface import routes as auth
from api.reporting.interface import (
    analysis_routes as analysis,
    report_routes as reports,
    template_routes as templates,
)
from api.scanning.interface import routes as scans
from api.school.interface import class_routes as classes, term_routes as terms
from api.shared.infrastructure.config import settings
from api.shared.interface import file_routes as files, health_routes as health

ROUTERS: tuple[APIRouter, ...] = (
    health.router,
    auth.router,
    classes.router,
    terms.router,
    assessments.router,
    scans.router,
    analysis.router,
    reports.router,
    certificates.router,
    templates.router,
    files.router,
)


def register(app: FastAPI) -> None:
    for router in ROUTERS:
        app.include_router(router, prefix=settings.API_PREFIX)
