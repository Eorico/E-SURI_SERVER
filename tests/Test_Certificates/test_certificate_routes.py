"""Certificate eligibility and release, over HTTP.

A learner who sat every assessment in a class earns a Certificate of
Completion; one who sat some earns Participation. Releasing is an
administrator action recorded in the audit trail, and it is deliberately not
something a teacher can do for their own class.
"""

from __future__ import annotations

import uuid


def path(class_id: str, suffix: str = "") -> str:
    return f"/api/v1/classes/{class_id}/certificates{suffix}"


# --------------------------------------------------------------------------- #
# Eligibility                                                                  #
# --------------------------------------------------------------------------- #
def test_reading_eligibility_needs_a_session(client, teacher_class):
    assert client.get(path(teacher_class["id"], "/eligibility")).status_code == 401


def test_a_teacher_can_read_eligibility_for_their_own_class(
    client, teacher_class, teacher_session
):
    """They hold CERTIFICATE_READ - they just cannot release."""
    response = client.get(
        path(teacher_class["id"], "/eligibility"), headers=teacher_session["headers"]
    )

    assert response.status_code == 200, response.text


def test_a_class_with_no_learners_has_nobody_eligible(
    client, teacher_class, teacher_session
):
    response = client.get(
        path(teacher_class["id"], "/eligibility"), headers=teacher_session["headers"]
    )

    assert response.json() == []


def test_another_teacher_cannot_read_it(client, teacher_class, sign_up):
    other = sign_up(
        last_name="Rizal",
        first_name="Jose",
        username="Teacher_Jose",
        email="jose@deped.gov.ph",
    )

    response = client.get(
        path(teacher_class["id"], "/eligibility"), headers=other["headers"]
    )

    assert response.status_code in (403, 404), response.text


def test_an_unknown_class_is_refused(client, teacher_session):
    response = client.get(
        path(str(uuid.uuid4()), "/eligibility"), headers=teacher_session["headers"]
    )

    assert response.status_code in (403, 404), response.text


# --------------------------------------------------------------------------- #
# The issued list                                                              #
# --------------------------------------------------------------------------- #
def test_nothing_is_issued_before_anything_is_released(
    client, teacher_class, teacher_session
):
    response = client.get(path(teacher_class["id"]), headers=teacher_session["headers"])

    assert response.status_code == 200, response.text
    assert response.json() == []


# --------------------------------------------------------------------------- #
# Releasing                                                                    #
# --------------------------------------------------------------------------- #
def test_releasing_needs_a_session(client, teacher_class):
    response = client.post(path(teacher_class["id"], "/release"), json={"student_ids": []})

    assert response.status_code == 401, response.text


def test_a_teacher_cannot_release_certificates(client, teacher_class, teacher_session):
    """CERTIFICATE_RELEASE belongs to the assessment coordinator alone."""
    response = client.post(
        path(teacher_class["id"], "/release"),
        json={"student_ids": []},
        headers=teacher_session["headers"],
    )

    assert response.status_code in (403, 422), response.text


def test_a_school_head_cannot_release_certificates(client, api_school, teacher_class, sign_up):
    head = sign_up(
        last_name="Magsaysay",
        first_name="Ramon",
        username="Head_Ramon",
        email="ramon@deped.gov.ph",
        role="administrator",
        admin_type="school_head",
    )

    response = client.post(
        path(teacher_class["id"], "/release"),
        json={"student_ids": []},
        headers=head["headers"],
    )

    assert response.status_code in (403, 422), response.text


def test_a_master_teacher_cannot_release_certificates(
    client, api_school, teacher_class, sign_up
):
    master = sign_up(
        last_name="Bonifacio",
        first_name="Ana",
        username="Master_Ana",
        email="ana@deped.gov.ph",
        role="administrator",
        admin_type="master_teacher",
        department_id=str(api_school["department"].id),
    )

    response = client.post(
        path(teacher_class["id"], "/release"),
        json={"student_ids": []},
        headers=master["headers"],
    )

    assert response.status_code in (403, 422), response.text


def test_the_coordinator_is_the_one_who_may(
    client, teacher_class, coordinator_session
):
    """Nothing to release in an empty class, but the permission is not the refusal."""
    response = client.post(
        path(teacher_class["id"], "/release"),
        json={"student_ids": []},
        headers=coordinator_session["headers"],
    )

    assert response.status_code != 403, response.text
