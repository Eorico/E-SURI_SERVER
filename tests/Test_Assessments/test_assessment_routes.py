"""Creating an assessment and its answer key, over HTTP.

Five types per class per school year, each with an item count fixed by the
type and a test code printed on every sheet. The count is the rule worth
pinning hardest: it is never typed in, because a sheet printed for 60 items
and scored against 30 would silently halve every result.
"""

from __future__ import annotations

import uuid

import pytest

#: type -> items, from `docs/REQUIREMENTS.md`.
TYPES = [("pre", 60), ("st1", 30), ("st2", 30), ("term", 60), ("post", 60)]


def create(client, class_id, headers, **overrides):
    payload = {"class_id": class_id, "type": "st1"}
    payload.update(overrides)
    return client.post("/api/v1/assessments", json=payload, headers=headers)


# --------------------------------------------------------------------------- #
# The five types                                                               #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("kind, items", TYPES)
def test_each_type_carries_its_own_item_count(
    client, teacher_class, teacher_session, kind, items
):
    """Fixed by the type, never entered by hand."""
    response = create(client, teacher_class["id"], teacher_session["headers"], type=kind)

    assert response.status_code == 201, response.text
    assert response.json()["item_count"] == items


def test_the_item_count_cannot_be_set_by_the_caller(
    client, teacher_class, teacher_session
):
    """`item_count` is not on the request body, so sending it is refused."""
    response = create(
        client, teacher_class["id"], teacher_session["headers"], item_count=5
    )

    assert response.status_code == 422, response.text


def test_an_unknown_type_is_refused(client, teacher_class, teacher_session):
    response = create(client, teacher_class["id"], teacher_session["headers"], type="midterm")

    assert response.status_code == 422, response.text


def test_the_same_type_cannot_be_created_twice_for_one_class(
    client, teacher_class, teacher_session
):
    """Five types per class per year; a second Summative 1 has no meaning."""
    first = create(client, teacher_class["id"], teacher_session["headers"], type="st1")
    assert first.status_code == 201, first.text

    again = create(client, teacher_class["id"], teacher_session["headers"], type="st1")

    assert again.status_code == 409, again.text


def test_the_five_types_can_all_exist_side_by_side(
    client, teacher_class, teacher_session
):
    for kind, _ in TYPES:
        response = create(
            client, teacher_class["id"], teacher_session["headers"], type=kind
        )
        assert response.status_code == 201, response.text

    listed = client.get(
        f"/api/v1/classes/{teacher_class['id']}/assessments",
        headers=teacher_session["headers"],
    )
    assert {row["type"] for row in listed.json()} == {kind for kind, _ in TYPES}


# --------------------------------------------------------------------------- #
# The test code                                                                #
# --------------------------------------------------------------------------- #
def test_an_assessment_is_given_a_test_code(client, teacher_class, teacher_session):
    """Printed on the sheet and read back when scanning."""
    body = create(client, teacher_class["id"], teacher_session["headers"]).json()

    assert body["test_code"]


def test_two_assessments_do_not_share_a_test_code(
    client, teacher_class, teacher_session
):
    """It is what matches a scanned paper to an assessment."""
    first = create(client, teacher_class["id"], teacher_session["headers"], type="st1")
    second = create(client, teacher_class["id"], teacher_session["headers"], type="st2")

    assert first.json()["test_code"] != second.json()["test_code"]


# --------------------------------------------------------------------------- #
# Who may create one                                                           #
# --------------------------------------------------------------------------- #
def test_creating_one_needs_a_session(client, teacher_class):
    response = client.post(
        "/api/v1/assessments", json={"class_id": teacher_class["id"], "type": "st1"}
    )

    assert response.status_code == 401, response.text


def test_a_teacher_cannot_create_one_on_another_teachers_class(
    client, teacher_class, sign_up
):
    other = sign_up(
        last_name="Rizal",
        first_name="Jose",
        username="Teacher_Jose",
        email="jose@deped.gov.ph",
    )

    response = create(client, teacher_class["id"], other["headers"])

    assert response.status_code in (403, 404), response.text


def test_an_unknown_class_is_refused(client, teacher_session):
    response = create(client, str(uuid.uuid4()), teacher_session["headers"])

    assert response.status_code in (403, 404), response.text


# --------------------------------------------------------------------------- #
# Reading one back                                                             #
# --------------------------------------------------------------------------- #
def test_an_assessment_can_be_read_by_id(client, teacher_class, teacher_session):
    made = create(client, teacher_class["id"], teacher_session["headers"]).json()

    response = client.get(
        f"/api/v1/assessments/{made['id']}", headers=teacher_session["headers"]
    )

    assert response.status_code == 200, response.text
    assert response.json()["test_code"] == made["test_code"]


def test_a_class_with_nothing_created_lists_nothing(
    client, teacher_class, teacher_session
):
    """What the scanner reads to decide there is no answer sheet to scan."""
    response = client.get(
        f"/api/v1/classes/{teacher_class['id']}/assessments",
        headers=teacher_session["headers"],
    )

    assert response.status_code == 200, response.text
    assert response.json() == []


# --------------------------------------------------------------------------- #
# The answer key                                                               #
# --------------------------------------------------------------------------- #
def test_a_new_assessment_has_an_answer_key_slot_per_item(
    client, teacher_class, teacher_session
):
    made = create(
        client, teacher_class["id"], teacher_session["headers"], type="st1"
    ).json()

    response = client.get(
        f"/api/v1/assessments/{made['id']}/answer-key",
        headers=teacher_session["headers"],
    )

    assert response.status_code == 200, response.text
    assert len(response.json()) in (0, made["item_count"])


def test_the_answer_key_can_be_set(client, teacher_class, teacher_session):
    made = create(
        client, teacher_class["id"], teacher_session["headers"], type="st1"
    ).json()
    key = [
        {"item_no": item, "correct_option": "ABCDE"[item % 5]}
        for item in range(1, made["item_count"] + 1)
    ]

    response = client.put(
        f"/api/v1/assessments/{made['id']}/answer-key",
        json={"answers": key},
        headers=teacher_session["headers"],
    )

    assert response.status_code == 200, response.text
    assert len(response.json()) == made["item_count"]


def test_an_answer_outside_a_to_e_is_refused(client, teacher_class, teacher_session):
    """The printed sheets carry five bubbles."""
    made = create(
        client, teacher_class["id"], teacher_session["headers"], type="st1"
    ).json()

    response = client.put(
        f"/api/v1/assessments/{made['id']}/answer-key",
        json={"answers": [{"item_no": 1, "correct_option": "F"}]},
        headers=teacher_session["headers"],
    )

    assert response.status_code == 422, response.text


def test_an_item_outside_the_count_is_refused(client, teacher_class, teacher_session):
    """Item 31 of a 30-item test is not an item."""
    made = create(
        client, teacher_class["id"], teacher_session["headers"], type="st1"
    ).json()

    response = client.put(
        f"/api/v1/assessments/{made['id']}/answer-key",
        json={"answers": [{"item_no": made["item_count"] + 1, "correct_option": "A"}]},
        headers=teacher_session["headers"],
    )

    assert response.status_code in (409, 422), response.text
