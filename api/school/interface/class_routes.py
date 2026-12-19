"""Classes, rosters and the reference data behind them."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from api.identity.domain.permissions import Permission
from api.identity.interface.security import Principal, Requires
from api.school.application.class_service import ClassService
from api.school.domain.model import LearningArea
from api.school.infrastructure.school_repository import (
    LearningAreaRepository,
    SchoolRepository,
    SectionRepository,
)
from api.school.interface.class_controller import ClassController
from api.school.interface.dependencies import (
    get_class_service,
    get_learning_areas,
    get_schools,
    get_sections,
)
from api.school.interface.schemas import (
    ClassCreate,
    ClassOut,
    EnrollRequest,
    LearningAreaCreate,
    LearningAreaOut,
    SchoolOut,
    SectionOut,
    StudentOut,
)
from api.shared.domain.errors import ConflictError, ValidationError


def controller(service: ClassService = Depends(get_class_service)) -> ClassController:
    return ClassController(service)


class ClassRoutes:
    def __init__(self) -> None:
        self.router = APIRouter(tags=["classes"])
        r = self.router

        # Reference data
        r.add_api_route("/school", self.school, methods=["GET"], response_model=SchoolOut | None)
        r.add_api_route("/learning-areas", self.learning_areas, methods=["GET"], response_model=list[LearningAreaOut])
        r.add_api_route(
            "/learning-areas", self.create_learning_area,
            methods=["POST"], response_model=LearningAreaOut, status_code=status.HTTP_201_CREATED,
        )
        r.add_api_route("/sections", self.sections, methods=["GET"], response_model=list[SectionOut])

        # Classes and rosters
        r.add_api_route("/classes", self.list_classes, methods=["GET"], response_model=list[ClassOut])
        r.add_api_route(
            "/classes", self.create_class,
            methods=["POST"], response_model=ClassOut, status_code=status.HTTP_201_CREATED,
        )
        r.add_api_route("/classes/{class_id}", self.get_class, methods=["GET"], response_model=ClassOut)
        r.add_api_route("/classes/{class_id}/roster", self.roster, methods=["GET"], response_model=list[StudentOut])
        r.add_api_route("/classes/{class_id}/roster", self.enroll, methods=["POST"], response_model=list[StudentOut])

    # ---------------------------------------------------------- reference data

    def school(
        self,
        _: Principal = Depends(Requires(Permission.CLASS_READ)),
        schools: SchoolRepository = Depends(get_schools),
    ) -> SchoolOut | None:
        record = schools.current()
        return SchoolOut.model_validate(record) if record else None

    def learning_areas(
        self,
        principal: Principal = Depends(Requires(Permission.CLASS_READ)),
        areas: LearningAreaRepository = Depends(get_learning_areas),
    ) -> list[LearningAreaOut]:
        records = (
            areas.ordered(principal.school_id) if principal.school_id else areas.list()
        )
        return [LearningAreaOut.model_validate(area) for area in records]

    def create_learning_area(
        self,
        payload: LearningAreaCreate,
        principal: Principal = Depends(Requires(Permission.SUBJECT_MANAGE)),
        areas: LearningAreaRepository = Depends(get_learning_areas),
    ) -> LearningAreaOut:
        """Add a subject.

        A subject is a sheet in the EQWART workbook, so creating one here is what
        makes that sheet appear on the next export - the exporter cuts it from the
        template's blank sheet. Coordinators and administrators only: a teacher
        adding a subject would change the shape of the document every other
        teacher submits into.
        """
        if principal.school_id is None:
            raise ValidationError("Your account is not attached to a school yet.")

        if areas.by_code(principal.school_id, payload.code) is not None:
            raise ConflictError(f"A subject with the code {payload.code} already exists.")

        area = areas.add(
            LearningArea(
                school_id=principal.school_id,
                code=payload.code,
                name=payload.name,
                # The tab is what the exporter looks for, so it defaults to the
                # subject's own name rather than something the user must invent.
                sheet_name=payload.sheet_name or payload.name,
                grade_level=payload.grade_level,
            )
        )
        return LearningAreaOut.model_validate(area)

    def sections(
        self,
        school_year: str,
        principal: Principal = Depends(Requires(Permission.CLASS_READ)),
        repo: SectionRepository = Depends(get_sections),
    ) -> list[SectionOut]:
        records = (
            repo.ordered(principal.school_id, school_year)
            if principal.school_id
            else repo.list(school_year=school_year)
        )
        return [SectionOut.model_validate(section) for section in records]

    # ------------------------------------------------------- classes, rosters

    def list_classes(
        self,
        principal: Principal = Depends(Requires(Permission.CLASS_READ)),
        ctrl: ClassController = Depends(controller),
    ) -> list[ClassOut]:
        return ctrl.list(principal)

    def create_class(
        self,
        payload: ClassCreate,
        principal: Principal = Depends(Requires(Permission.CLASS_MANAGE)),
        ctrl: ClassController = Depends(controller),
    ) -> ClassOut:
        return ctrl.create(principal, payload)

    def get_class(
        self,
        class_id: uuid.UUID,
        principal: Principal = Depends(Requires(Permission.CLASS_READ)),
        ctrl: ClassController = Depends(controller),
    ) -> ClassOut:
        return ctrl.get(principal, class_id)

    def roster(
        self,
        class_id: uuid.UUID,
        principal: Principal = Depends(Requires(Permission.CLASS_READ)),
        ctrl: ClassController = Depends(controller),
    ) -> list[StudentOut]:
        return ctrl.roster(principal, class_id)

    def enroll(
        self,
        class_id: uuid.UUID,
        payload: EnrollRequest,
        principal: Principal = Depends(Requires(Permission.CLASS_MANAGE)),
        ctrl: ClassController = Depends(controller),
    ) -> list[StudentOut]:
        return ctrl.enroll(principal, class_id, payload)


router = ClassRoutes().router