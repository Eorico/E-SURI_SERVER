"""Staff administration: what role a colleague holds, and whether they may sign in.

Kept apart from `AuthService`, which is about proving who someone is. This is
about what an administrator decides for somebody else, and it changes for
different reasons (single responsibility).

`RoleDetails` holds the checks both share - registration and promotion build
the same role details - so the rules are written once.
"""

from __future__ import annotations

import uuid

from api.identity.domain.account import AdministratorProfile, Profile
from api.identity.domain.roles import AdminType, UserRole
from api.identity.infrastructure.profile_repository import (
    CoordinatorAssignmentRepository,
    ProfileRepository,
)
from api.school.infrastructure.school_repository import DepartmentRepository, LearningAreaRepository
from api.shared.domain.errors import ValidationError


class RoleDetails:
    """What each role carries beside it, checked against the school's records.

    An administrator carries their kind (and a master teacher their
    department); a subject coordinator carries their learning area. The shape
    rules live on the entities; what needs a lookup - does that department
    exist? - is checked here.
    """

    def __init__(
        self,
        learning_areas: LearningAreaRepository,
        assignments: CoordinatorAssignmentRepository,
        departments: DepartmentRepository | None = None,
    ):
        self.learning_areas = learning_areas
        self.assignments = assignments
        self.departments = departments

    def for_administrator(
        self,
        role: UserRole,
        admin_type: AdminType | None,
        department_id: uuid.UUID | None,
    ) -> AdministratorProfile | None:
        """Build the embedded administrator record, or refuse the combination."""
        if role is not UserRole.administrator:
            if admin_type is not None:
                raise ValidationError("Only an administrator account has an administrator type.")
            return None

        if admin_type is None:
            raise ValidationError("Choose which kind of administrator this account is.")

        if admin_type is AdminType.master_teacher:
            if department_id is None:
                raise ValidationError("A master teacher oversees one department; choose it.")
            # The department has to exist, or their reports would filter on an
            # id that matches nothing and come back permanently empty.
            if self.departments is not None and self.departments.get(department_id) is None:
                raise ValidationError("That department does not exist.")
        elif department_id is not None:
            raise ValidationError(
                "Only a master teacher is scoped to a department - an assessment "
                "coordinator and a school head see the whole school."
            )

        return AdministratorProfile(admin_type=admin_type, department_id=department_id)

    def assign_learning_area(self, profile: Profile, learning_area_id: uuid.UUID | None) -> None:
        """A coordinator's area is embedded beside the profile, never on it."""
        if learning_area_id is None:
            raise ValidationError("A coordinator must be scoped to a learning area.")
        if self.learning_areas.get(learning_area_id) is None:
            raise ValidationError("That learning area does not exist.")
        self.assignments.assign(profile, learning_area_id)


class StaffService:
    def __init__(
        self,
        profiles: ProfileRepository,
        learning_areas: LearningAreaRepository,
        assignments: CoordinatorAssignmentRepository,
        departments: DepartmentRepository | None = None,
    ):
        self.profiles = profiles
        self.assignments = assignments
        self.role_details = RoleDetails(learning_areas, assignments, departments)

    def assign_role(
        self,
        *,
        user_id: uuid.UUID,
        role: UserRole,
        learning_area_id: uuid.UUID | None = None,
        admin_type: AdminType | None = None,
        department_id: uuid.UUID | None = None,
    ) -> Profile:
        """Administrator action: promote, demote or scope a colleague.

        An administrator is saved as one of the three kinds - assessment
        coordinator, master teacher or school head - or not at all. This used
        to take the role alone, so promoting someone to `administrator` saved
        them with no kind. The server then granted them nothing, which was
        safe, but the interface sent them to the assessment coordinator's
        workspace, where every panel answered 403: an account that could sign
        in and do nothing. The same check registration runs is run here.
        """
        profile = self._get(user_id)

        # Validated before anything is written, so a refused promotion leaves
        # the account exactly as it was rather than half-changed.
        details = self.role_details.for_administrator(role, admin_type, department_id)

        if role is UserRole.subject_coordinator:
            area_id = learning_area_id or profile.learning_area_id
            # Role first: the embedded assignment is refused on a profile that
            # is not a coordinator, so the role has to change before it is set.
            # `administrator_profile` goes in the same write - see below.
            self.profiles.update(profile, role=role, administrator_profile=None)
            self.role_details.assign_learning_area(profile, area_id)
        else:
            self.assignments.clear_for(profile)
            # Role and administrator details in one write, never apart.
            #
            # Clearing the details on a demotion matters as much as setting
            # them on a promotion. A profile is refused on load if it carries
            # administrator details without the administrator role, so a
            # demoted administrator who kept theirs could no longer be read -
            # locked out the next time they signed in.
            self.profiles.update(profile, role=role, administrator_profile=details)

        return profile

    def set_active(self, user_id: uuid.UUID, is_active: bool) -> Profile:
        return self.profiles.update(self._get(user_id), is_active=is_active)

    def _get(self, user_id: uuid.UUID) -> Profile:
        profile = self.profiles.get(user_id)
        if profile is None:
            raise ValidationError("That account does not exist.")
        return profile
