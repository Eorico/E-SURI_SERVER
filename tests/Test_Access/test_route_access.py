"""Who reaches which endpoint, as one table.

`test_permission_table.py` asserts the grants. These assert that the routes
actually enforce them, which is a different claim: a permission nobody checks
is a comment. Every row is one role against one endpoint, so a route that
loses its guard fails here by name rather than by someone noticing.

The School Head is the row to read first. They hold three permissions and no
teaching permission at all, so most of this table is a 403 for them - which is
the thing that was wrong in the code before the permission table existed.
"""

from __future__ import annotations

import uuid

import pytest

ROLES = ("teacher", "coordinator", "assessment", "master", "head")


@pytest.fixture
def accounts(client, api_school, sign_up):
    """One confirmed account per role, all in the same school."""
    department_id = str(api_school["department"].id)
    return {
        "teacher": sign_up(
            last_name="Dela Cruz",
            first_name="Maria",
            username="Teacher_Maria",
            email="maria@deped.gov.ph",
        ),
        "coordinator": sign_up(
            last_name="Rizal",
            first_name="Jose",
            username="Coord_Jose",
            email="jose@deped.gov.ph",
            role="subject_coordinator",
            learning_area_id=str(api_school["learning_area"].id),
        ),
        "assessment": sign_up(
            last_name="Gonzales",
            first_name="Eorico",
            username="Admin_Eorico",
            email="eorico@deped.gov.ph",
            role="administrator",
            admin_type="assessment_coordinator",
        ),
        "master": sign_up(
            last_name="Bonifacio",
            first_name="Ana",
            username="Master_Ana",
            email="ana@deped.gov.ph",
            role="administrator",
            admin_type="master_teacher",
            department_id=department_id,
        ),
        "head": sign_up(
            last_name="Magsaysay",
            first_name="Ramon",
            username="Head_Ramon",
            email="ramon@deped.gov.ph",
            role="administrator",
            admin_type="school_head",
        ),
    }


def reaches(client, accounts, role, method, path, **kwargs):
    """True when the account is not refused for lack of permission.

    A 404 counts as reaching it: the guard let them through and the thing
    simply is not there. Only 403 means the permission was the refusal.
    """
    response = client.request(
        method, path, headers=accounts[role]["headers"], **kwargs
    )
    return response.status_code != 403


# --------------------------------------------------------------------------- #
# Opening and closing the cycle                                                #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "role, allowed",
    [
        ("teacher", False),
        ("coordinator", False),
        ("assessment", True),
        ("master", False),
        ("head", False),
    ],
)
def test_only_the_assessment_coordinator_opens_a_term(client, accounts, role, allowed):
    got = reaches(
        client,
        accounts,
        role,
        "POST",
        "/api/v1/terms",
        json={"school_year": "2026", "term_no": 1},
    )

    assert got is allowed


@pytest.mark.parametrize("role", ROLES)
def test_everyone_signed_in_can_see_which_term_it_is(client, accounts, role):
    """Every workspace names its term, including a school head's."""
    assert reaches(client, accounts, role, "GET", "/api/v1/terms")


# --------------------------------------------------------------------------- #
# The report template                                                          #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "role, allowed",
    [
        ("teacher", False),
        ("coordinator", False),
        ("assessment", True),
        ("master", False),
        ("head", True),
    ],
)
def test_who_may_read_the_template(client, accounts, role, allowed):
    """The school head may look; only the coordinator may replace."""
    got = reaches(client, accounts, role, "GET", "/api/v1/admin/report-templates")

    assert got is allowed


@pytest.mark.parametrize(
    "role, allowed",
    [
        ("teacher", False),
        ("coordinator", False),
        ("assessment", True),
        ("master", False),
        ("head", False),
    ],
)
def test_who_may_replace_the_template(client, accounts, role, allowed):
    got = reaches(
        client,
        accounts,
        role,
        "POST",
        f"/api/v1/admin/report-templates/{uuid.uuid4()}/activate",
    )

    assert got is allowed


# --------------------------------------------------------------------------- #
# Staff and roles                                                              #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "role, allowed",
    [
        ("teacher", False),
        ("coordinator", False),
        ("assessment", True),
        ("master", True),
        ("head", False),
    ],
)
def test_who_may_read_the_staff_list(client, accounts, role, allowed):
    """USER_READ: the coordinator and the master teacher, nobody else."""
    got = reaches(client, accounts, role, "GET", "/api/v1/auth/users")

    assert got is allowed


# --------------------------------------------------------------------------- #
# Classes and scanning                                                         #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "role, allowed",
    [
        ("teacher", True),
        ("coordinator", True),
        ("assessment", True),
        ("master", True),
        ("head", False),
    ],
)
def test_who_may_see_classes(client, accounts, role, allowed):
    """The school head holds no teaching permission, so no classes."""
    got = reaches(client, accounts, role, "GET", "/api/v1/classes")

    assert got is allowed


@pytest.mark.parametrize(
    "role, allowed",
    [
        ("teacher", True),
        ("coordinator", True),
        ("assessment", True),
        ("master", True),
        ("head", False),
    ],
)
def test_who_may_scan(client, accounts, role, allowed):
    got = reaches(
        client,
        accounts,
        role,
        "POST",
        f"/api/v1/assessments/{uuid.uuid4()}/scan",
        files={"image": ("sheet.jpg", b"\xff\xd8\xff0000", "image/jpeg")},
    )

    assert got is allowed


# --------------------------------------------------------------------------- #
# Your own account                                                             #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("role", ROLES)
def test_everyone_can_read_their_own_profile(client, accounts, role):
    response = client.request(
        "GET", "/api/v1/auth/me", headers=accounts[role]["headers"]
    )

    assert response.status_code == 200, response.text


@pytest.mark.parametrize("role", ROLES)
def test_every_account_reports_the_permissions_it_holds(client, accounts, role):
    """Advisory for the interface; the routes enforce the same list anyway."""
    body = client.get("/api/v1/auth/me", headers=accounts[role]["headers"]).json()

    assert isinstance(body["permissions"], list)
    assert body["permissions"], "an account with no permissions can do nothing"


def test_the_school_head_holds_exactly_three_permissions(client, accounts):
    """Export the workbook, read school-wide reports, view the template."""
    body = client.get("/api/v1/auth/me", headers=accounts["head"]["headers"]).json()

    assert set(body["permissions"]) == {
        "eqwart:export",
        "reports:read:school",
        "template:read",
    }


def test_the_assessment_coordinator_holds_the_most(client, accounts):
    """They run the cycle, so their set is a superset of a teacher's."""
    held = {
        role: set(
            client.get(
                "/api/v1/auth/me", headers=accounts[role]["headers"]
            ).json()["permissions"]
        )
        for role in ROLES
    }

    assert held["teacher"] < held["assessment"]
    assert held["coordinator"] < held["assessment"]


def test_a_master_teacher_reads_their_department_not_the_school(client, accounts):
    """Granting school-wide would make the department filter decorative."""
    held = set(
        client.get(
            "/api/v1/auth/me", headers=accounts["master"]["headers"]
        ).json()["permissions"]
    )

    assert "reports:read:department" in held
    assert "reports:read:school" not in held


# --------------------------------------------------------------------------- #
# No session at all                                                            #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "method, path",
    [
        ("GET", "/api/v1/classes"),
        ("GET", "/api/v1/terms"),
        ("GET", "/api/v1/auth/me"),
        ("GET", "/api/v1/auth/users"),
        ("GET", "/api/v1/admin/report-templates"),
        ("POST", "/api/v1/terms"),
    ],
)
def test_nothing_is_reachable_without_a_session(client, method, path):
    response = client.request(method, path, json={})

    assert response.status_code == 401, response.text
