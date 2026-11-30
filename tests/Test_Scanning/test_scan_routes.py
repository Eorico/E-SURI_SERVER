"""The scanning endpoints, over HTTP.

These cover the guards rather than the optics: who may scan, what is refused
before a single pixel is read, and that the submission endpoints are closed to
everyone but the teacher who owns the class. Reading an actual sheet needs a
photograph of one, and `Test_Scanning/test_mark_classification.py` covers the
decision that photograph would feed.
"""

from __future__ import annotations

import uuid


def an_image(content: bytes = b"\xff\xd8\xff" + b"0" * 64):
    return {"image": ("sheet.jpg", content, "image/jpeg")}


def make_assessment(client, class_id, headers, kind="st1", with_key=True):
    """An assessment, with its answer key filled unless a test wants it empty.

    Scanning is refused until the key is complete - there is nothing to score
    against - so a test that wants to reach the image checks has to get past
    that rule first.
    """
    response = client.post(
        "/api/v1/assessments", json={"class_id": class_id, "type": kind}, headers=headers
    )
    assert response.status_code == 201, response.text
    made = response.json()

    if with_key:
        keyed = client.put(
            f"/api/v1/assessments/{made['id']}/answer-key",
            json={
                "answers": [
                    {"item_no": item, "correct_option": "ABCDE"[item % 5]}
                    for item in range(1, made["item_count"] + 1)
                ]
            },
            headers=headers,
        )
        assert keyed.status_code == 200, keyed.text

    return made


# --------------------------------------------------------------------------- #
# Who may scan                                                                 #
# --------------------------------------------------------------------------- #
def test_scanning_needs_a_session(client, teacher_class, teacher_session):
    made = make_assessment(client, teacher_class["id"], teacher_session["headers"])

    response = client.post(f"/api/v1/assessments/{made['id']}/scan", files=an_image())

    assert response.status_code == 401, response.text


def test_a_teacher_cannot_scan_into_another_teachers_assessment(
    client, teacher_class, teacher_session, sign_up
):
    made = make_assessment(client, teacher_class["id"], teacher_session["headers"])
    other = sign_up(
        last_name="Rizal",
        first_name="Jose",
        username="Teacher_Jose",
        email="jose@deped.gov.ph",
    )

    response = client.post(
        f"/api/v1/assessments/{made['id']}/scan",
        files=an_image(),
        headers=other["headers"],
    )

    assert response.status_code in (403, 404), response.text


def test_a_school_head_holds_no_scanning_permission(
    client, teacher_class, teacher_session, sign_up
):
    """They have no teaching permission at all - no classes, no scanning."""
    made = make_assessment(client, teacher_class["id"], teacher_session["headers"])
    head = sign_up(
        last_name="Magsaysay",
        first_name="Ramon",
        username="Head_Ramon",
        email="ramon@deped.gov.ph",
        role="administrator",
        admin_type="school_head",
    )

    response = client.post(
        f"/api/v1/assessments/{made['id']}/scan",
        files=an_image(),
        headers=head["headers"],
    )

    assert response.status_code == 403, response.text


def test_scanning_into_an_unknown_assessment_is_refused(client, teacher_session):
    response = client.post(
        f"/api/v1/assessments/{uuid.uuid4()}/scan",
        files=an_image(),
        headers=teacher_session["headers"],
    )

    assert response.status_code in (403, 404), response.text


# --------------------------------------------------------------------------- #
# What is refused before the optics                                            #
# --------------------------------------------------------------------------- #
def test_a_request_with_no_image_is_refused(client, teacher_class, teacher_session):
    made = make_assessment(client, teacher_class["id"], teacher_session["headers"])

    response = client.post(
        f"/api/v1/assessments/{made['id']}/scan", headers=teacher_session["headers"]
    )

    assert response.status_code == 422, response.text


def test_an_empty_file_is_refused(client, teacher_class, teacher_session):
    made = make_assessment(client, teacher_class["id"], teacher_session["headers"])

    response = client.post(
        f"/api/v1/assessments/{made['id']}/scan",
        files={"image": ("sheet.jpg", b"", "image/jpeg")},
        headers=teacher_session["headers"],
    )

    assert response.status_code in (400, 422), response.text


def test_something_that_is_not_an_image_is_refused(
    client, teacher_class, teacher_session
):
    """Labelled as a JPEG, but the bytes decide."""
    made = make_assessment(client, teacher_class["id"], teacher_session["headers"])

    response = client.post(
        f"/api/v1/assessments/{made['id']}/scan",
        files={"image": ("sheet.jpg", b"<html>not a sheet</html>", "image/jpeg")},
        headers=teacher_session["headers"],
    )

    assert response.status_code in (400, 422), response.text
    assert response.status_code != 500, "a bad upload must not reach a stack trace"


def test_scanning_is_refused_until_the_answer_key_is_finished(
    client, teacher_class, teacher_session
):
    """There is nothing to score against, so the paper is not consumed.

    Refused as a conflict rather than silently scoring every item wrong, which
    is what an empty key would otherwise produce.
    """
    made = make_assessment(
        client, teacher_class["id"], teacher_session["headers"], with_key=False
    )

    response = client.post(
        f"/api/v1/assessments/{made['id']}/scan",
        files=an_image(),
        headers=teacher_session["headers"],
    )

    assert response.status_code == 409, response.text
    assert "answer key" in response.json()["error"]["message"].lower()


def test_a_partly_finished_answer_key_is_not_enough(
    client, teacher_class, teacher_session
):
    """Half a key would score the other half zero for everyone."""
    made = make_assessment(
        client, teacher_class["id"], teacher_session["headers"], with_key=False
    )
    client.put(
        f"/api/v1/assessments/{made['id']}/answer-key",
        json={"answers": [{"item_no": 1, "correct_option": "A"}]},
        headers=teacher_session["headers"],
    )

    response = client.post(
        f"/api/v1/assessments/{made['id']}/scan",
        files=an_image(),
        headers=teacher_session["headers"],
    )

    assert response.status_code == 409, response.text


# --------------------------------------------------------------------------- #
# Reading submissions back                                                     #
# --------------------------------------------------------------------------- #
def test_an_assessment_nobody_has_sat_lists_no_submissions(
    client, teacher_class, teacher_session
):
    made = make_assessment(client, teacher_class["id"], teacher_session["headers"])

    response = client.get(
        f"/api/v1/assessments/{made['id']}/submissions",
        headers=teacher_session["headers"],
    )

    assert response.status_code == 200, response.text
    assert response.json() == []


def test_listing_submissions_needs_a_session(client, teacher_class, teacher_session):
    made = make_assessment(client, teacher_class["id"], teacher_session["headers"])

    response = client.get(f"/api/v1/assessments/{made['id']}/submissions")

    assert response.status_code == 401, response.text


def test_another_teacher_cannot_list_them(
    client, teacher_class, teacher_session, sign_up
):
    made = make_assessment(client, teacher_class["id"], teacher_session["headers"])
    other = sign_up(
        last_name="Rizal",
        first_name="Jose",
        username="Teacher_Jose",
        email="jose@deped.gov.ph",
    )

    response = client.get(
        f"/api/v1/assessments/{made['id']}/submissions", headers=other["headers"]
    )

    assert response.status_code in (403, 404), response.text


# --------------------------------------------------------------------------- #
# Approving and resolving                                                      #
# --------------------------------------------------------------------------- #
def test_approving_an_unknown_submission_is_refused(client, teacher_session):
    response = client.post(
        f"/api/v1/submissions/{uuid.uuid4()}/approve", headers=teacher_session["headers"]
    )

    assert response.status_code in (403, 404), response.text


def test_approving_needs_a_session(client):
    response = client.post(f"/api/v1/submissions/{uuid.uuid4()}/approve")

    assert response.status_code == 401, response.text


def test_resolving_an_unknown_submission_is_refused(client, teacher_session):
    response = client.post(
        f"/api/v1/submissions/{uuid.uuid4()}/resolve",
        json={"resolutions": [{"item_no": 1, "marked_option": "A"}]},
        headers=teacher_session["headers"],
    )

    assert response.status_code in (403, 404, 422), response.text


def test_reading_responses_needs_a_session(client):
    response = client.get(f"/api/v1/submissions/{uuid.uuid4()}/responses")

    assert response.status_code == 401, response.text
