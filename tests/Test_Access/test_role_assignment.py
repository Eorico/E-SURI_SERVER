"""Promoting and demoting a colleague - and the three kinds of administrator.

An administrator is saved as an assessment coordinator, a master teacher or a
school head, never as a bare "administrator". The kind decides their
permissions and their workspace, so one without a kind could sign in and do
nothing. Registration always required it; promoting someone did not, and these
pin that it now does.

Demoting is pinned too. A profile carrying administrator details without the
administrator role is refused when it is read back, so a demoted administrator
who kept those details would be locked out on their next sign-in.
"""

from __future__ import annotations

import pytest

from api.identity.domain.account import AdministratorProfile, Profile
from api.identity.domain.roles import AdminType, UserRole

KINDS = ("assessment_coordinator", "master_teacher", "school_head")


def promote(client, coordinator, user_id, **params):
    return client.post(
        f"/api/v1/auth/users/{user_id}/role",
        params=params,
        headers=coordinator["headers"],
    )


def stored(client, user_id) -> dict:
    """The document as it sits in the database, not as the API describes it."""
    return client.database["users"].find_one({"_id": user_id})


@pytest.fixture
def colleague(client, sign_up):
    """A teacher who is about to be promoted."""
    return sign_up(
        last_name="Teves",
        first_name="Danielle",
        username="Teacher_Teves",
        email="teves@deped.gov.ph",
    )


# --------------------------------------------------------------------------- #
# Promoting to administrator                                                   #
# --------------------------------------------------------------------------- #
def test_promoting_without_a_kind_is_refused(client, coordinator_session, colleague):
    """This is the gap: it used to save a bare "administrator"."""
    response = promote(
        client, coordinator_session, colleague["profile"]["id"], role="administrator"
    )

    assert response.status_code == 422, response.text
    assert "kind of administrator" in response.json()["error"]["message"]


def test_a_refused_promotion_leaves_the_account_as_it_was(
    client, coordinator_session, colleague
):
    """Checked before anything is written, so nothing is left half-changed."""
    user_id = colleague["profile"]["id"]

    promote(client, coordinator_session, user_id, role="administrator")

    document = stored(client, user_id)
    assert document["role"] == "teacher/subject-teacher"
    assert document.get("administrator_profile") is None


@pytest.mark.parametrize("kind", ["assessment_coordinator", "school_head"])
def test_each_school_wide_kind_is_saved_as_itself(
    client, coordinator_session, colleague, kind
):
    user_id = colleague["profile"]["id"]

    response = promote(client, coordinator_session, user_id, role="administrator", admin_type=kind)

    assert response.status_code == 200, response.text
    document = stored(client, user_id)
    # The kind is spelled out in the role itself, not left in a second field.
    assert document["role"] == "administrator/" + kind.replace("_", "-")
    assert "admin_type" not in (document.get("administrator_profile") or {})


def test_a_master_teacher_is_saved_with_their_department(
    client, api_school, coordinator_session, colleague
):
    user_id = colleague["profile"]["id"]
    department = str(api_school["department"].id)

    response = promote(
        client,
        coordinator_session,
        user_id,
        role="administrator",
        admin_type="master_teacher",
        department_id=department,
    )

    assert response.status_code == 200, response.text
    document = stored(client, user_id)
    assert document["role"] == "administrator/master-teacher"
    assert document["administrator_profile"]["department_id"] == department


def test_a_master_teacher_without_a_department_is_refused(
    client, coordinator_session, colleague
):
    """Their reports filter on it; without one they would never see anything."""
    response = promote(
        client,
        coordinator_session,
        colleague["profile"]["id"],
        role="administrator",
        admin_type="master_teacher",
    )

    assert response.status_code == 422, response.text


def test_a_school_wide_kind_cannot_be_given_a_department(
    client, api_school, coordinator_session, colleague
):
    response = promote(
        client,
        coordinator_session,
        colleague["profile"]["id"],
        role="administrator",
        admin_type="school_head",
        department_id=str(api_school["department"].id),
    )

    assert response.status_code == 422, response.text


def test_an_unknown_kind_is_refused(client, coordinator_session, colleague):
    response = promote(
        client,
        coordinator_session,
        colleague["profile"]["id"],
        role="administrator",
        admin_type="principal",
    )

    assert response.status_code == 422, response.text


def test_a_kind_on_a_role_that_is_not_administrator_is_refused(
    client, coordinator_session, colleague
):
    response = promote(
        client,
        coordinator_session,
        colleague["profile"]["id"],
        role="subject_teacher",
        admin_type="school_head",
    )

    assert response.status_code == 422, response.text


def test_the_promoted_account_gets_its_kinds_permissions(
    client, mailbox, coordinator_session, colleague
):
    """The point of saving the kind: it is what they are then allowed to do."""
    user_id = colleague["profile"]["id"]
    promote(client, coordinator_session, user_id, role="administrator", admin_type="school_head")

    signed_in = client.post(
        "/api/v1/auth/login",
        json={"email": colleague["email"], "password": colleague["password"]},
    )

    assert signed_in.status_code == 200, signed_in.text
    profile = signed_in.json()["profile"]
    assert profile["admin_type"] == "school_head"
    assert set(profile["permissions"]) == {
        "eqwart:export",
        "reports:read:school",
        "template:read",
    }


# --------------------------------------------------------------------------- #
# Demoting                                                                     #
# --------------------------------------------------------------------------- #
def test_demoting_an_administrator_clears_their_details(
    client, coordinator_session, colleague
):
    user_id = colleague["profile"]["id"]
    promote(client, coordinator_session, user_id, role="administrator", admin_type="school_head")

    response = promote(client, coordinator_session, user_id, role="subject_teacher")

    assert response.status_code == 200, response.text
    document = stored(client, user_id)
    assert document["role"] == "teacher/subject-teacher"
    assert document.get("administrator_profile") is None


def test_a_demoted_administrator_can_still_sign_in(client, coordinator_session, colleague):
    """The lockout this prevents: the leftover details made the record unreadable."""
    user_id = colleague["profile"]["id"]
    promote(client, coordinator_session, user_id, role="administrator", admin_type="school_head")
    promote(client, coordinator_session, user_id, role="subject_teacher")

    response = client.post(
        "/api/v1/auth/login",
        json={"email": colleague["email"], "password": colleague["password"]},
    )

    assert response.status_code == 200, response.text
    assert response.json()["profile"]["role"] == "subject_teacher"


def test_demoting_to_coordinator_also_clears_them(
    client, api_school, coordinator_session, colleague
):
    user_id = colleague["profile"]["id"]
    promote(client, coordinator_session, user_id, role="administrator", admin_type="school_head")

    response = promote(
        client,
        coordinator_session,
        user_id,
        role="subject_coordinator",
        learning_area_id=str(api_school["learning_area"].id),
    )

    assert response.status_code == 200, response.text
    document = stored(client, user_id)
    assert document["role"] == "teacher/subject-coordinator"
    assert document.get("administrator_profile") is None


# --------------------------------------------------------------------------- #
# Who may do any of this                                                       #
# --------------------------------------------------------------------------- #
def test_a_teacher_cannot_promote_anyone(client, teacher_session, colleague):
    response = promote(
        client,
        teacher_session,
        colleague["profile"]["id"],
        role="administrator",
        admin_type="assessment_coordinator",
    )

    assert response.status_code == 403, response.text


def test_a_teacher_cannot_promote_themselves(client, teacher_session):
    """The obvious escalation."""
    response = promote(
        client,
        teacher_session,
        teacher_session["profile"]["id"],
        role="administrator",
        admin_type="assessment_coordinator",
    )

    assert response.status_code == 403, response.text


# --------------------------------------------------------------------------- #
# The model                                                                    #
# --------------------------------------------------------------------------- #
def test_an_administrator_without_a_kind_cannot_even_be_constructed():
    """The last line: a path nobody has written yet cannot save one either."""
    with pytest.raises(ValueError, match="assessment coordinator"):
        Profile(role=UserRole.administrator, last_name="Teves", first_name="Danielle")


@pytest.mark.parametrize("kind", KINDS)
def test_each_kind_constructs(kind):
    details = AdministratorProfile(
        admin_type=AdminType(kind),
        department_id=__import__("uuid").uuid4() if kind == "master_teacher" else None,
    )

    profile = Profile(
        role=UserRole.administrator,
        last_name="Teves",
        first_name="Danielle",
        administrator_profile=details,
    )

    assert profile.admin_type is AdminType(kind)
