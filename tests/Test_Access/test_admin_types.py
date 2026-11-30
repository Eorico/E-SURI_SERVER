"""The three kinds of administrator.

All three hold the `administrator` role, so the role alone cannot tell them
apart: an assessment coordinator runs the cycle, a master teacher sees one
department, and a school head reads the whole school without administering
any of it. These pin the parts that can tell them apart, and the registration
rules that stop an account being created without a type to be told apart by.
"""

from __future__ import annotations

import uuid

import pytest

from api.identity.domain.account import AdministratorProfile, Profile
from api.identity.domain.roles import AdminType, RoleName, UserRole
from api.school.domain.model import TermStatus
from db import seed_data


# --------------------------------------------------------------------------- #
# The vocabulary                                                             #
# --------------------------------------------------------------------------- #
def test_administrator_splits_into_three_types():
    assert [kind.value for kind in AdminType] == [
        "assessment_coordinator",
        "master_teacher",
        "school_head",
    ]


def test_the_three_types_all_sit_under_one_role():
    """They are administrators first; the type narrows what they reach."""
    for kind in AdminType:
        name = RoleName(UserRole.administrator, kind)
        assert str(name).startswith("administrator/")
        assert name.role is UserRole.administrator


def test_administrator_details_cannot_be_attached_to_anyone_else():
    """The rule the composite foreign key to `(id, role)` used to enforce.

    It decides whose reports someone can read, so attaching it to a teacher
    would be a privilege escalation rather than a tidiness problem.
    """
    details = AdministratorProfile(admin_type=AdminType.school_head)
    for role in (UserRole.subject_teacher, UserRole.subject_coordinator):
        with pytest.raises(Exception):
            Profile(
                last_name="A", first_name="B", role=role, administrator_profile=details
            )


# --------------------------------------------------------------------------- #
# Who reaches what                                                           #
# --------------------------------------------------------------------------- #
def principal_for(admin_type: AdminType | None, department_id=None):
    from api.identity.interface.security import CurrentUser, Principal

    details = (
        AdministratorProfile(admin_type=admin_type, department_id=department_id)
        if admin_type
        else None
    )
    profile = Profile(
        last_name="Dela Cruz",
        first_name="Maria",
        role=UserRole.administrator if admin_type else UserRole.subject_teacher,
        is_active=True,
        administrator_profile=details,
    )
    return Principal(user=CurrentUser(uuid.uuid4(), "a@b.ph", None), profile=profile)


@pytest.mark.parametrize(
    "admin_type, school_wide",
    [
        (AdminType.assessment_coordinator, True),
        (AdminType.school_head, True),
        # The whole point of the department filter.
        (AdminType.master_teacher, False),
        (None, False),
    ],
)
def test_who_reads_the_whole_school(admin_type, school_wide):
    department = uuid.uuid4() if admin_type is AdminType.master_teacher else None
    assert principal_for(admin_type, department).sees_whole_school is school_wide


def test_a_teacher_has_no_admin_type():
    principal = principal_for(None)
    assert principal.admin_type is None
    assert principal.department_id is None


def test_a_master_teacher_exposes_their_department():
    department = uuid.uuid4()
    assert principal_for(AdminType.master_teacher, department).department_id == department


@pytest.mark.parametrize("admin_type", list(AdminType))
def test_every_type_is_recognised_as_an_administrator(admin_type):
    department = uuid.uuid4() if admin_type is AdminType.master_teacher else None
    principal = principal_for(admin_type, department)
    assert principal.role is UserRole.administrator
    assert principal.is_admin_type(admin_type)


def test_a_type_check_does_not_match_a_different_type():
    principal = principal_for(AdminType.school_head)
    assert not principal.is_admin_type(AdminType.assessment_coordinator)


# --------------------------------------------------------------------------- #
# Registering as an administrator                                            #
# --------------------------------------------------------------------------- #
class TestAdministratorRegistration:
    """The "Position" and "Department" the account spec asks for at sign-up.

    An administrator account carries one of three types, and the type is not
    decoration: it decides which dashboard they land on and how far their
    reports reach. An account without one has nowhere to go, so it is refused
    rather than defaulted - guessing would silently grant or withhold the
    school-wide view.
    """

    @pytest.fixture
    def service(self, db):
        from api.identity.infrastructure.session_repository import (
            EmailTokenRepository,
            SessionRepository,
        )
        from api.identity.infrastructure.profile_repository import (
            CoordinatorAssignmentRepository,
            ProfileRepository,
        )
        from api.school.infrastructure.school_repository import (
            DepartmentRepository,
            LearningAreaRepository,
            SchoolRepository,
        )
        from api.identity.application.auth_service import AuthService
        from api.identity.infrastructure.auth_gateway import MongoAuthGateway
        from api.shared.infrastructure.mail import NullMailer

        profiles = ProfileRepository(db)
        return AuthService(
            gateway=MongoAuthGateway(
                profiles, SessionRepository(db), EmailTokenRepository(db)
            ),
            profiles=profiles,
            schools=SchoolRepository(db),
            learning_areas=LearningAreaRepository(db),
            assignments=CoordinatorAssignmentRepository(db),
            mailer=NullMailer(),
            departments=DepartmentRepository(db),
        )

    def enrol(self, service, **overrides):
        payload = dict(
            last_name="Dela Cruz",
            first_name="Maria",
            middle_initial=None,
            suffix=None,
            username="mdelacruz",
            email="maria@deped.gov.ph",
            password="a-long-enough-pass-1!",
            role=UserRole.subject_teacher,
            school_id=None,
            learning_area_id=None,
        )
        payload.update(overrides)
        return service.register(**payload)

    @pytest.mark.parametrize(
        "admin_type",
        [AdminType.assessment_coordinator, AdminType.school_head],
    )
    def test_the_school_wide_types_register_without_a_department(
        self, service, admin_type
    ):
        profile = self.enrol(
            service, role=UserRole.administrator, admin_type=admin_type
        )
        assert profile.admin_type is admin_type
        assert profile.department_id is None

    def test_a_master_teacher_registers_with_one(self, service, department):
        profile = self.enrol(
            service,
            role=UserRole.administrator,
            admin_type=AdminType.master_teacher,
            department_id=department.id,
        )
        assert profile.admin_type is AdminType.master_teacher
        assert profile.department_id == department.id

    def test_an_administrator_without_a_type_is_refused(self, service):
        """Defaulting would silently grant or withhold the school-wide view."""
        from api.shared.domain.errors import ValidationError

        with pytest.raises(ValidationError):
            self.enrol(service, role=UserRole.administrator)

    def test_a_master_teacher_without_a_department_is_refused(self, service):
        from api.shared.domain.errors import ValidationError

        with pytest.raises(ValidationError):
            self.enrol(
                service,
                role=UserRole.administrator,
                admin_type=AdminType.master_teacher,
            )

    def test_a_department_that_does_not_exist_is_refused(self, service):
        """Otherwise their reports filter on an id that matches nothing and
        come back permanently, inexplicably empty."""
        from api.shared.domain.errors import ValidationError

        with pytest.raises(ValidationError):
            self.enrol(
                service,
                role=UserRole.administrator,
                admin_type=AdminType.master_teacher,
                department_id=uuid.uuid4(),
            )

    def test_a_teacher_cannot_claim_an_administrator_type(self, service):
        from api.shared.domain.errors import ValidationError

        with pytest.raises(ValidationError):
            self.enrol(
                service,
                role=UserRole.subject_teacher,
                admin_type=AdminType.school_head,
            )

    def test_a_school_wide_type_cannot_take_a_department(self, service, department):
        from api.shared.domain.errors import ValidationError

        with pytest.raises(ValidationError):
            self.enrol(
                service,
                role=UserRole.administrator,
                admin_type=AdminType.school_head,
                department_id=department.id,
            )

    def test_the_type_survives_to_the_response(self, service):
        """The client routes on it, so it has to cross the wire."""
        from api.identity.interface.schemas import ProfileOut

        profile = self.enrol(
            service,
            role=UserRole.administrator,
            admin_type=AdminType.assessment_coordinator,
        )
        published = ProfileOut.model_validate(profile)
        assert published.admin_type is AdminType.assessment_coordinator
