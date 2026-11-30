"""Creating and reading a class, over HTTP.

A class is the pairing of a section and a learning area for one term. It is
what everything downstream hangs off - assessments, scans, scores, the
workbook - so the rules worth pinning are the ones that decide whose class it
is and which term it lands in.
"""

from __future__ import annotations


# --------------------------------------------------------------------------- #
# Creating one                                                                 #
# --------------------------------------------------------------------------- #
def test_a_teacher_can_create_a_class(client, api_school, open_term, teacher_session):
    response = client.post(
        "/api/v1/classes",
        json={
            "section_id": str(api_school["section"].id),
            "learning_area_id": str(api_school["learning_area"].id),
            "school_year": open_term["school_year"],
        },
        headers=teacher_session["headers"],
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["section"]["name"] == "ACAD STEM 11-1"
    assert body["learning_area"]["code"] == "GENSCI"


def test_the_class_belongs_to_the_teacher_who_created_it(teacher_class, teacher_session):
    """Not to whoever was named in the request - there is no field for that."""
    assert teacher_class["teacher_id"] == teacher_session["profile"]["id"]


def test_a_class_is_given_a_code(teacher_class):
    """Printed on the sheet, so it cannot be blank."""
    assert teacher_class["class_code"]


def test_the_same_section_and_subject_cannot_be_paired_twice(
    client, api_school, open_term, teacher_class, teacher_session
):
    """Two classes for one section and subject would split the same roster."""
    again = client.post(
        "/api/v1/classes",
        json={
            "section_id": str(api_school["section"].id),
            "learning_area_id": str(api_school["learning_area"].id),
            "school_year": open_term["school_year"],
        },
        headers=teacher_session["headers"],
    )

    assert again.status_code == 409, again.text


def test_an_unknown_section_is_refused(client, api_school, open_term, teacher_session):
    import uuid

    response = client.post(
        "/api/v1/classes",
        json={
            "section_id": str(uuid.uuid4()),
            "learning_area_id": str(api_school["learning_area"].id),
            "school_year": open_term["school_year"],
        },
        headers=teacher_session["headers"],
    )

    assert response.status_code in (404, 422), response.text


def test_creating_a_class_needs_a_session(client, api_school, open_term):
    response = client.post(
        "/api/v1/classes",
        json={
            "section_id": str(api_school["section"].id),
            "learning_area_id": str(api_school["learning_area"].id),
            "school_year": open_term["school_year"],
        },
    )

    assert response.status_code == 401, response.text


# --------------------------------------------------------------------------- #
# Reading them back                                                            #
# --------------------------------------------------------------------------- #
def test_a_teacher_sees_their_own_class(client, teacher_class, teacher_session):
    response = client.get("/api/v1/classes", headers=teacher_session["headers"])

    assert response.status_code == 200, response.text
    assert [row["id"] for row in response.json()] == [teacher_class["id"]]


def test_a_teacher_does_not_see_another_teachers_class(
    client, teacher_class, sign_up
):
    """The server scopes the list; the browser does no filtering."""
    other = sign_up(
        last_name="Rizal",
        first_name="Jose",
        username="Teacher_Jose",
        email="jose@deped.gov.ph",
    )

    response = client.get("/api/v1/classes", headers=other["headers"])

    assert response.status_code == 200, response.text
    assert response.json() == []


def test_the_list_carries_the_section_and_subject(client, teacher_class, teacher_session):
    """Not ids the client would have to resolve itself."""
    row = client.get("/api/v1/classes", headers=teacher_session["headers"]).json()[0]

    assert row["section"]["grade_level"] == 11
    assert row["learning_area"]["name"] == "General Science"


def test_a_class_can_be_read_by_id(client, teacher_class, teacher_session):
    response = client.get(
        f"/api/v1/classes/{teacher_class['id']}", headers=teacher_session["headers"]
    )

    assert response.status_code == 200, response.text
    assert response.json()["id"] == teacher_class["id"]


def test_another_teacher_cannot_read_it_by_id(client, teacher_class, sign_up):
    """Knowing the id is not permission to read it."""
    other = sign_up(
        last_name="Rizal",
        first_name="Jose",
        username="Teacher_Jose",
        email="jose@deped.gov.ph",
    )

    response = client.get(
        f"/api/v1/classes/{teacher_class['id']}", headers=other["headers"]
    )

    assert response.status_code in (403, 404), response.text


# --------------------------------------------------------------------------- #
# The roster                                                                   #
# --------------------------------------------------------------------------- #
def test_a_new_class_has_an_empty_roster(client, teacher_class, teacher_session):
    response = client.get(
        f"/api/v1/classes/{teacher_class['id']}/roster",
        headers=teacher_session["headers"],
    )

    assert response.status_code == 200, response.text
    assert response.json() == []
