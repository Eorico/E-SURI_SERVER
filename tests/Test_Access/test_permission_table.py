"""Who may do what.

The grant table in `api/identity/domain/permissions.py` is the only statement of these
rules, so this is where it is checked against the account spec rather than
against itself. The matrix at the bottom is the part worth reading: it is the
spec in a form that fails when the code drifts from it.

The case that mattered most when this was written: every administrator passed
`require_admin`, so a **school head** - who the spec gives nothing but "view
and download the overall EQWART" - could upload a workbook template, release
certificates and promote colleagues.
"""

from __future__ import annotations

import uuid

import pytest

from api.identity.domain.account import AdministratorProfile, CoordinatorAssignment, Profile
from api.identity.domain.permissions import Permission, describe, permissions_for
from api.identity.domain.roles import AdminType, UserRole
from api.identity.interface.security import CurrentUser, Principal


def principal_for(role: UserRole, admin_type: AdminType | None = None) -> Principal:
    details = (
        AdministratorProfile(
            admin_type=admin_type,
            department_id=uuid.uuid4() if admin_type is AdminType.master_teacher else None,
        )
        if admin_type
        else None
    )
    profile = Profile(
        last_name="Dela Cruz",
        first_name="Maria",
        role=role,
        administrator_profile=details,
        coordinator_assignment=(
            CoordinatorAssignment(learning_area_id=uuid.uuid4())
            if role is UserRole.subject_coordinator
            else None
        ),
    )
    return Principal(user=CurrentUser(uuid.uuid4(), "a@b.ph", None), profile=profile)


#: Every kind of account, by the name the spec uses.
ACCOUNTS = {
    "subject teacher": (UserRole.subject_teacher, None),
    "subject coordinator": (UserRole.subject_coordinator, None),
    "assessment coordinator": (UserRole.administrator, AdminType.assessment_coordinator),
    "master teacher": (UserRole.administrator, AdminType.master_teacher),
    "school head": (UserRole.administrator, AdminType.school_head),
}


def holders(permission: Permission) -> set[str]:
    """Which accounts hold a permission, by name."""
    return {
        name
        for name, (role, admin_type) in ACCOUNTS.items()
        if permission in permissions_for(role, admin_type)
    }


# --------------------------------------------------------------------------- #
# The spec, as a matrix                                                        #
# --------------------------------------------------------------------------- #
EXPECTED: dict[Permission, set[str]] = {
    # "Same feature of subject teacher +++" - everyone who teaches, which is
    # everyone except the school head.
    Permission.CLASS_MANAGE: {
        "subject teacher",
        "subject coordinator",
        "assessment coordinator",
        "master teacher",
    },
    Permission.ASSESSMENT_MANAGE: {
        "subject teacher",
        "subject coordinator",
        "assessment coordinator",
        "master teacher",
    },
    Permission.SCAN_MANAGE: {
        "subject teacher",
        "subject coordinator",
        "assessment coordinator",
        "master teacher",
    },
    # "Can encode Least Mastered Competency" - the coordinator role and the
    # two administrator types that also coordinate.
    Permission.LEAST_MASTERED_ENCODE: {
        "subject coordinator",
        "assessment coordinator",
        "master teacher",
    },
    # "Open and close a TERM and School Year" - the assessment coordinator.
    Permission.TERM_MANAGE: {"assessment coordinator"},
    # "Can released Certificate of Completion" - likewise.
    Permission.CERTIFICATE_RELEASE: {"assessment coordinator"},
    # The admin uploads the template; only the one who runs the cycle.
    Permission.TEMPLATE_MANAGE: {"assessment coordinator"},
    # Handing out roles is the same account.
    Permission.ROLE_ASSIGN: {"assessment coordinator"},
    # "Can view all reports" / "Can View, download overall report of ETWART".
    Permission.REPORTS_READ_SCHOOL: {"assessment coordinator", "school head"},
    # "...all reports of class and subjects under their department".
    Permission.REPORTS_READ_DEPARTMENT: {"master teacher"},
}


@pytest.mark.parametrize("permission, expected", sorted(EXPECTED.items(), key=lambda p: p[0].value))
def test_the_grant_table_matches_the_spec(permission, expected):
    assert holders(permission) == expected, (
        f"{permission.value}: held by {sorted(holders(permission))}, "
        f"spec says {sorted(expected)}"
    )


# --------------------------------------------------------------------------- #
# The school head: the account the old role check got wrong                    #
# --------------------------------------------------------------------------- #
class TestSchoolHead:
    """Reads and downloads the overall workbook. Nothing else."""

    @pytest.fixture
    def head(self) -> Principal:
        return principal_for(UserRole.administrator, AdminType.school_head)

    def test_they_can_read_the_school_wide_report(self, head):
        assert head.can(Permission.REPORTS_READ_SCHOOL)
        assert head.can(Permission.EQWART_EXPORT)

    @pytest.mark.parametrize(
        "permission",
        [
            Permission.TEMPLATE_MANAGE,
            Permission.ROLE_ASSIGN,
            Permission.CERTIFICATE_RELEASE,
            Permission.TERM_MANAGE,
            Permission.SUBJECT_MANAGE,
        ],
    )
    def test_they_cannot_administer_anything(self, head, permission):
        """`require_admin` granted every one of these."""
        assert not head.can(permission)

    @pytest.mark.parametrize(
        "permission",
        [
            Permission.CLASS_MANAGE,
            Permission.ASSESSMENT_MANAGE,
            Permission.SCAN_MANAGE,
            Permission.ANALYSIS_READ,
        ],
    )
    def test_they_have_no_teaching_work(self, head, permission):
        """The spec gives them no classes, so there is nothing to scan or mark."""
        assert not head.can(permission)


# --------------------------------------------------------------------------- #
# The other administrator types                                                #
# --------------------------------------------------------------------------- #
class TestMasterTeacher:
    @pytest.fixture
    def master(self) -> Principal:
        return principal_for(UserRole.administrator, AdminType.master_teacher)

    def test_they_read_their_department_and_not_the_school(self, master):
        """Granting the school-wide read would make the filter decorative."""
        assert master.can(Permission.REPORTS_READ_DEPARTMENT)
        assert not master.can(Permission.REPORTS_READ_SCHOOL)

    def test_they_still_teach(self, master):
        assert master.can(Permission.CLASS_MANAGE, Permission.SCAN_MANAGE)

    def test_they_do_not_run_the_cycle(self, master):
        assert not master.can(Permission.TERM_MANAGE)
        assert not master.can(Permission.TEMPLATE_MANAGE)
        assert not master.can(Permission.ROLE_ASSIGN)


class TestAssessmentCoordinator:
    @pytest.fixture
    def coordinator(self) -> Principal:
        return principal_for(UserRole.administrator, AdminType.assessment_coordinator)

    def test_they_run_the_cycle(self, coordinator):
        assert coordinator.can(
            Permission.TERM_MANAGE,
            Permission.CERTIFICATE_RELEASE,
            Permission.TEMPLATE_MANAGE,
            Permission.ROLE_ASSIGN,
        )

    def test_they_see_the_whole_school(self, coordinator):
        assert coordinator.can(Permission.REPORTS_READ_SCHOOL)

    def test_they_still_teach(self, coordinator):
        assert coordinator.can(Permission.CLASS_MANAGE, Permission.SCAN_MANAGE)


# --------------------------------------------------------------------------- #
# Teaching roles                                                               #
# --------------------------------------------------------------------------- #
class TestTeachingRoles:
    def test_a_teacher_runs_their_own_work_and_nothing_else(self):
        teacher = principal_for(UserRole.subject_teacher)
        assert teacher.can(
            Permission.CLASS_MANAGE, Permission.ASSESSMENT_MANAGE, Permission.SCAN_MANAGE
        )
        assert not teacher.can(Permission.REPORTS_READ_SCHOOL)
        assert not teacher.can(Permission.LEAST_MASTERED_ENCODE)
        assert not teacher.can(Permission.ROLE_ASSIGN)

    def test_a_coordinator_is_a_teacher_plus_their_area(self):
        """"Same feature sa subject teacher but may added tab"."""
        coordinator = principal_for(UserRole.subject_coordinator)
        teacher = principal_for(UserRole.subject_teacher)

        assert teacher.permissions < coordinator.permissions, "strictly more"
        assert coordinator.can(Permission.LEAST_MASTERED_ENCODE, Permission.REPORT_MANAGE)

    def test_a_coordinator_does_not_run_the_cycle(self):
        coordinator = principal_for(UserRole.subject_coordinator)
        assert not coordinator.can(Permission.TERM_MANAGE)
        assert not coordinator.can(Permission.CERTIFICATE_RELEASE)


# --------------------------------------------------------------------------- #
# The table itself                                                             #
# --------------------------------------------------------------------------- #
class TestGrantTable:
    def test_an_administrator_with_no_type_gets_nothing(self):
        """The type says how far they reach, so defaulting it would either
        grant the school-wide view to someone who should not have it or
        withhold it from someone who should."""
        assert permissions_for(UserRole.administrator, None) == frozenset()

    def test_every_permission_is_held_by_somebody(self):
        """One nobody holds is either a dead route or a rule written wrong."""
        granted = set().union(
            *(permissions_for(role, kind) for role, kind in ACCOUNTS.values())
        )
        assert set(Permission) - granted == set()

    def test_every_permission_has_a_refusal_that_says_what_to_do(self):
        """"Forbidden" leaves someone with nowhere to go."""
        for permission in Permission:
            message = describe(permission)
            assert message.endswith("."), permission
            assert len(message) > 25, f"{permission.value}: {message!r} is too vague"

    def test_only_the_teaching_accounts_overlap(self):
        """A school head shares nothing with a subject teacher."""
        head = permissions_for(UserRole.administrator, AdminType.school_head)
        teacher = permissions_for(UserRole.subject_teacher)
        assert head & teacher == frozenset()
