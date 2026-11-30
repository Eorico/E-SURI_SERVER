"""Who may see a class, and who may change one.

The rule in one place rather than spelled out wherever a class is read: an
administrator sees every class, a subject coordinator sees their learning
area's, and a teacher sees their own. Only the teacher who owns a class - or
an administrator - may change it.
"""

from __future__ import annotations

import uuid
from typing import Protocol

from api.identity.domain.roles import UserRole
from api.school.domain.model import Class


class Viewer(Protocol):
    """Whoever is asking. `Principal` is one; so is anything shaped like it."""

    @property
    def id(self) -> uuid.UUID: ...

    @property
    def role(self) -> UserRole: ...

    @property
    def learning_area_id(self) -> uuid.UUID | None: ...


def sees_every_class(viewer: Viewer) -> bool:
    return viewer.role is UserRole.administrator


def coordinated_area(viewer: Viewer) -> uuid.UUID | None:
    """The learning area a coordinator oversees, or None for anyone else."""
    if viewer.role is UserRole.subject_coordinator:
        return viewer.learning_area_id
    return None


def can_view(viewer: Viewer, record: Class) -> bool:
    return (
        sees_every_class(viewer)
        or record.teacher_id == viewer.id
        or coordinated_area(viewer) == record.learning_area_id
    )


def can_edit(viewer: Viewer, record: Class) -> bool:
    return sees_every_class(viewer) or record.teacher_id == viewer.id
