"""The DepEd report template, over HTTP.

DepEd reissues the item-analysis workbook most years. The assessment
coordinator uploads the new one; the server reads its structure and proves the
mapping by filling a test copy before it can go live. The rules worth pinning
are who may replace it - it decides what every export in the school produces -
and that a template which could not be mapped cannot be activated.
"""

from __future__ import annotations

import uuid

BASE = "/api/v1/admin/report-templates"


def upload(client, headers, content=b"not really a workbook", name="eqwart.xlsx"):
    return client.post(
        BASE,
        files={
            "file": (
                name,
                content,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        data={"school_year": "2026-2027", "grade_level": "11"},
        headers=headers,
    )


# --------------------------------------------------------------------------- #
# Who may read it                                                              #
# --------------------------------------------------------------------------- #
def test_listing_templates_needs_a_session(client):
    assert client.get(BASE).status_code == 401


def test_the_coordinator_can_list_them(client, coordinator_session):
    response = client.get(BASE, headers=coordinator_session["headers"])

    assert response.status_code == 200, response.text
    assert response.json() == []


def test_the_school_head_can_read_but_is_not_the_one_who_uploads(
    client, api_school, sign_up
):
    """TEMPLATE_READ without TEMPLATE_MANAGE: they can see which one is live."""
    head = sign_up(
        last_name="Magsaysay",
        first_name="Ramon",
        username="Head_Ramon",
        email="ramon@deped.gov.ph",
        role="administrator",
        admin_type="school_head",
    )

    assert client.get(BASE, headers=head["headers"]).status_code == 200
    assert upload(client, head["headers"]).status_code == 403


def test_a_teacher_holds_neither(client, api_school, teacher_session):
    assert client.get(BASE, headers=teacher_session["headers"]).status_code == 403
    assert upload(client, teacher_session["headers"]).status_code == 403


def test_a_master_teacher_holds_neither(client, api_school, sign_up):
    master = sign_up(
        last_name="Bonifacio",
        first_name="Ana",
        username="Master_Ana",
        email="ana@deped.gov.ph",
        role="administrator",
        admin_type="master_teacher",
        department_id=str(api_school["department"].id),
    )

    assert client.get(BASE, headers=master["headers"]).status_code == 403
    assert upload(client, master["headers"]).status_code == 403


# --------------------------------------------------------------------------- #
# Uploading                                                                    #
# --------------------------------------------------------------------------- #
def test_uploading_needs_a_session(client):
    response = client.post(
        BASE,
        files={"file": ("eqwart.xlsx", b"x", "application/octet-stream")},
        data={"school_year": "2026-2027", "grade_level": "11"},
    )

    assert response.status_code == 401, response.text


def test_a_file_that_is_not_a_workbook_is_refused(client, coordinator_session):
    """Refused cleanly rather than reaching a stack trace."""
    response = upload(client, coordinator_session["headers"], content=b"<html>no</html>")

    assert response.status_code in (400, 409, 422), response.text
    assert response.status_code != 500


def test_a_missing_school_year_is_refused(client, coordinator_session):
    response = client.post(
        BASE,
        files={"file": ("eqwart.xlsx", b"x", "application/octet-stream")},
        data={"grade_level": "11"},
        headers=coordinator_session["headers"],
    )

    assert response.status_code == 422, response.text


def test_a_grade_level_outside_the_school_is_refused(client, coordinator_session):
    response = client.post(
        BASE,
        files={"file": ("eqwart.xlsx", b"x", "application/octet-stream")},
        data={"school_year": "2026-2027", "grade_level": "99"},
        headers=coordinator_session["headers"],
    )

    assert response.status_code == 422, response.text


# --------------------------------------------------------------------------- #
# Activating                                                                   #
# --------------------------------------------------------------------------- #
def test_activating_an_unknown_template_is_a_404(client, coordinator_session):
    response = client.post(
        f"{BASE}/{uuid.uuid4()}/activate", headers=coordinator_session["headers"]
    )

    assert response.status_code == 404, response.text


def test_activating_needs_the_managing_permission(client, api_school, sign_up):
    head = sign_up(
        last_name="Magsaysay",
        first_name="Ramon",
        username="Head_Ramon",
        email="ramon@deped.gov.ph",
        role="administrator",
        admin_type="school_head",
    )

    response = client.post(f"{BASE}/{uuid.uuid4()}/activate", headers=head["headers"])

    assert response.status_code == 403, response.text


def test_reading_an_unknown_template_is_a_404(client, coordinator_session):
    response = client.get(
        f"{BASE}/{uuid.uuid4()}", headers=coordinator_session["headers"]
    )

    assert response.status_code == 404, response.text


def test_dry_running_an_unknown_template_is_a_404(client, coordinator_session):
    response = client.post(
        f"{BASE}/{uuid.uuid4()}/dry-run", headers=coordinator_session["headers"]
    )

    assert response.status_code == 404, response.text
