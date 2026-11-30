"""How the identity context's services are built for a request.

Each provider assembles a service from its repositories, so routes depend on
the service and never construct collaborators themselves (dependency
inversion). Swapping an implementation means changing one provider.
"""

from __future__ import annotations

from fastapi import Depends
from pymongo.database import Database

from api.identity.application.auth_service import AuthService
from api.identity.application.staff_service import StaffService
from api.identity.infrastructure.auth_gateway import MongoAuthGateway
from api.identity.infrastructure.profile_repository import (
    CoordinatorAssignmentRepository,
    ProfileRepository,
)
from api.identity.infrastructure.session_repository import EmailTokenRepository, SessionRepository
from api.school.infrastructure.school_repository import (
    DepartmentRepository,
    LearningAreaRepository,
    SchoolRepository,
)
from api.shared.infrastructure.mongo import get_db
from api.shared.interface.dependencies import repository

get_profiles = repository(ProfileRepository)


def get_auth_service(db: Database = Depends(get_db)) -> AuthService:
    return AuthService(
        gateway=MongoAuthGateway(
            profiles=ProfileRepository(db),
            sessions=SessionRepository(db),
            email_tokens=EmailTokenRepository(db),
        ),
        departments=DepartmentRepository(db),
        profiles=ProfileRepository(db),
        schools=SchoolRepository(db),
        learning_areas=LearningAreaRepository(db),
        assignments=CoordinatorAssignmentRepository(db),
    )


def get_staff_service(db: Database = Depends(get_db)) -> StaffService:
    return StaffService(
        profiles=ProfileRepository(db),
        learning_areas=LearningAreaRepository(db),
        assignments=CoordinatorAssignmentRepository(db),
        departments=DepartmentRepository(db),
    )
