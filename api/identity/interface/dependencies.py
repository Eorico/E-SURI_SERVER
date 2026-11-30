"""Dependency wiring.

Every service is built here from repositories, so routes depend on an
abstraction and never construct their own collaborators (DIP). Swapping a
component — an in-memory object store for tests, a different scanner — means
changing one provider.
"""

from __future__ import annotations

from fastapi import Depends
from pymongo.database import Database

from api.identity.application.auth_service import AuthService, MongoAuthGateway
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


def get_profiles(db: Database = Depends(get_db)) -> ProfileRepository:
    return ProfileRepository(db)
