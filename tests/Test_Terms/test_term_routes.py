"""Opening and closing a term, over HTTP.

`test_term_service.py` covers the rules. These cover who may invoke them and
what the endpoints return - including the shorthand the form relies on, where
typing 2026 has to come back as 2026-2027 before anything is created.
"""

from __future__ import annotations

import uuid


# --------------------------------------------------------------------------- #
# The school-year shorthand                                                    #
# --------------------------------------------------------------------------- #
def test_a_typed_year_is_previewed_before_anything_is_created(
    client, coordinator_session
):
    """What the form shows under the box as the coordinator types."""
    response = client.get(
        "/api/v1/terms/preview-year?year=2026", headers=coordinator_session["headers"]
    )

    assert response.status_code == 200, response.text
    assert response.json()["school_year"] == "2026-2027"


def test_a_full_range_previews_as_itself(client, coordinator_session):
    response = client.get(
        "/api/v1/terms/preview-year?year=2026-2027",
        headers=coordinator_session["headers"],
    )

    assert response.json()["school_year"] == "2026-2027"


def test_a_year_that_is_not_one_is_refused_by_the_preview(
    client, coordinator_session
):
    """So the form can say so before the term is opened, not after."""
    response = client.get(
        "/api/v1/terms/preview-year?year=banana",
        headers=coordinator_session["headers"],
    )

    assert response.status_code in (400, 422), response.text


def test_opening_a_term_stores_the_derived_year(client, coordinator_session):
    response = client.post(
        "/api/v1/terms",
        json={"school_year": "2026", "term_no": 1},
        headers=coordinator_session["headers"],
    )

    assert response.status_code == 201, response.text
    assert response.json()["school_year"] == "2026-2027"
    assert response.json()["label"] == "Term 1 · 2026-2027"


# --------------------------------------------------------------------------- #
# Who may open one                                                             #
# --------------------------------------------------------------------------- #
def test_opening_a_term_needs_a_session(client):
    response = client.post("/api/v1/terms", json={"school_year": "2026", "term_no": 1})

    assert response.status_code == 401, response.text


def test_a_teacher_cannot_open_a_term(client, api_school, teacher_session):
    """TERM_MANAGE belongs to the assessment coordinator alone."""
    response = client.post(
        "/api/v1/terms",
        json={"school_year": "2026", "term_no": 1},
        headers=teacher_session["headers"],
    )

    assert response.status_code == 403, response.text


def test_a_school_head_cannot_open_a_term(client, api_school, sign_up):
    head = sign_up(
        last_name="Magsaysay",
        first_name="Ramon",
        username="Head_Ramon",
        email="ramon@deped.gov.ph",
        role="administrator",
        admin_type="school_head",
    )

    response = client.post(
        "/api/v1/terms",
        json={"school_year": "2026", "term_no": 1},
        headers=head["headers"],
    )

    assert response.status_code == 403, response.text


def test_a_master_teacher_cannot_open_a_term(client, api_school, sign_up):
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
        "/api/v1/terms",
        json={"school_year": "2026", "term_no": 1},
        headers=master["headers"],
    )

    assert response.status_code == 403, response.text


# --------------------------------------------------------------------------- #
# Reading them                                                                 #
# --------------------------------------------------------------------------- #
def test_any_signed_in_account_can_see_which_term_it_is(
    client, open_term, teacher_session
):
    """Every workspace names the term it is showing, including a school head's."""
    response = client.get("/api/v1/terms", headers=teacher_session["headers"])

    assert response.status_code == 200, response.text
    assert [row["label"] for row in response.json()] == [open_term["label"]]


def test_a_school_head_can_read_the_term_list(client, open_term, sign_up):
    """They hold no teaching permission, and the calendar is not class data."""
    head = sign_up(
        last_name="Magsaysay",
        first_name="Ramon",
        username="Head_Ramon",
        email="ramon@deped.gov.ph",
        role="administrator",
        admin_type="school_head",
    )

    response = client.get("/api/v1/terms", headers=head["headers"])

    assert response.status_code == 200, response.text
    assert len(response.json()) == 1


def test_reading_the_term_list_needs_a_session(client, open_term):
    assert client.get("/api/v1/terms").status_code == 401


def test_the_active_term_is_the_open_one(client, open_term, teacher_session):
    response = client.get("/api/v1/terms/active", headers=teacher_session["headers"])

    assert response.status_code == 200, response.text
    assert response.json()["id"] == open_term["id"]


def test_there_is_no_active_term_before_one_is_opened(
    client, api_school, coordinator_session
):
    """Null, not an error - the dashboard renders "no term open" from this."""
    response = client.get("/api/v1/terms/active", headers=coordinator_session["headers"])

    assert response.status_code == 200, response.text
    assert response.json() is None


# --------------------------------------------------------------------------- #
# Closing and reopening                                                        #
# --------------------------------------------------------------------------- #
def test_the_coordinator_can_close_a_term(client, open_term, coordinator_session):
    response = client.post(
        f"/api/v1/terms/{open_term['id']}/close", headers=coordinator_session["headers"]
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "closed"


def test_a_teacher_cannot_close_a_term(client, open_term, teacher_session):
    response = client.post(
        f"/api/v1/terms/{open_term['id']}/close", headers=teacher_session["headers"]
    )

    assert response.status_code == 403, response.text


def test_a_closed_term_can_be_reopened(client, open_term, coordinator_session):
    """A term ended a day early, with a section still unscanned."""
    client.post(
        f"/api/v1/terms/{open_term['id']}/close", headers=coordinator_session["headers"]
    )

    response = client.post(
        f"/api/v1/terms/{open_term['id']}/reopen",
        headers=coordinator_session["headers"],
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "open"


def test_opening_a_second_term_closes_the_first(client, open_term, coordinator_session):
    """Two open terms would make "which term is this scan in?" ambiguous."""
    second = client.post(
        "/api/v1/terms",
        json={"school_year": "2026", "term_no": 2},
        headers=coordinator_session["headers"],
    )
    assert second.status_code == 201, second.text

    first = client.get(
        f"/api/v1/terms/{open_term['id']}", headers=coordinator_session["headers"]
    )
    assert first.json()["status"] == "closed"


def test_last_terms_work_survives_the_next_one_being_opened(
    client, teacher_class, open_term, coordinator_session
):
    """The whole point of a term: the old one keeps its classes."""
    client.post(
        "/api/v1/terms",
        json={"school_year": "2026", "term_no": 2},
        headers=coordinator_session["headers"],
    )

    previous = client.get(
        f"/api/v1/terms/{open_term['id']}", headers=coordinator_session["headers"]
    ).json()

    assert previous["class_count"] == 1


def test_a_new_term_starts_empty(client, teacher_class, coordinator_session):
    second = client.post(
        "/api/v1/terms",
        json={"school_year": "2026", "term_no": 2},
        headers=coordinator_session["headers"],
    ).json()

    assert second["class_count"] == 0


def test_an_unknown_term_is_a_404(client, coordinator_session):
    response = client.get(
        f"/api/v1/terms/{uuid.uuid4()}", headers=coordinator_session["headers"]
    )

    assert response.status_code == 404, response.text
