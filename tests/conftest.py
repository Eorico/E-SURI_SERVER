"""Shared fixtures.

The suite runs against `mongomock`, an in-process MongoDB. That is a deliberate
choice with a known limit: mongomock implements most of the query language but
not the server, so it does **not** enforce unique indexes, run TTL deletion, or
execute `$lookup` the way a real cluster does. What it does do is exercise every
line of the repository layer - the filters, the projections, the embedded-array
reads and writes, the id coercion - with no network and no cluster.

So the division is:

* **Here**, with mongomock: that the code issues the queries it means to, and
  that documents round-trip.
* **`scripts/doctor.py`**, against the real cluster: that the indexes exist and
  are unique, that the TTL is applied, and that the connection works at all.

Anything that needs the server to be real belongs in the second place, and the
tests that would be misleading here say so rather than pretending.
"""

from __future__ import annotations

import uuid
from datetime import date

import mongomock
import pytest

from api.assessment.domain.model import AnswerKey, Assessment, AssessmentType
from api.identity.domain.account import Profile
from api.identity.domain.roles import UserRole
from api.scanning.domain.model import Response
from api.school.domain.model import (
    Class,
    Department,
    Enrollment,
    LearningArea,
    School,
    Section,
    Student,
)
from api.shared.infrastructure.config import settings

#: A signing key for the tests. Set here rather than in `.env` so the suite
#: never depends on a developer's local configuration, and never picks up a
#: real one.
TEST_JWT_SECRET = "test-signing-key-not-used-anywhere-real-0123456789"


@pytest.fixture(autouse=True)
def signing_key(monkeypatch):
    monkeypatch.setattr(settings, "JWT_SECRET", TEST_JWT_SECRET)


@pytest.fixture(autouse=True)
def no_real_cluster(monkeypatch):
    """Skip the startup ping that warms the real cluster's connection.

    Every test has its own in-process database, so that ping could only reach
    out to whatever MONGODB_URI names - and wait seconds for it each time an
    app starts.
    """
    monkeypatch.setattr("api.main.ping", lambda: 0.0)


@pytest.fixture(autouse=True)
def empty_cache():
    """A fresh cache per test.

    The cache is process-global by design - one per worker - while each test
    gets its own database. Without this a cached read from one test would be
    served to the next, which looks exactly like a repository returning
    somebody else's data.
    """
    from api.shared.infrastructure.cache import cache

    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def db():
    """A fresh in-process database per test."""
    # `tz_aware=True` matches the real client - see `api/shared/infrastructure/mongo.py`. Without
    # it the suite would read naive datetimes where production reads aware ones,
    # and the expiry checks would pass here and fail there.
    client = mongomock.MongoClient(tz_aware=True)
    return client["esuri_test"]


@pytest.fixture
def school(db) -> School:
    from api.school.infrastructure.school_repository import SchoolRepository

    return SchoolRepository(db).add(
        School(
            name="Paliparan III Senior High School",
            division="Dasmarinas City",
            cluster="Cluster VIII",
            school_year="2025-2026",
        )
    )


@pytest.fixture
def department(db, school) -> Department:
    from api.shared.infrastructure.repository import MongoRepository

    class Departments(MongoRepository[Department]):
        model = Department

    return Departments(db).add(
        Department(school_id=school.id, code="SCIENCE", name="Science")
    )


@pytest.fixture
def learning_area(db, school, department) -> LearningArea:
    from api.school.infrastructure.school_repository import LearningAreaRepository

    return LearningAreaRepository(db).add(
        LearningArea(
            school_id=school.id,
            code="GENSCI",
            name="General Science",
            sheet_name="Gen Sci",
            department_id=department.id,
        )
    )


@pytest.fixture
def section(db, school) -> Section:
    from api.school.infrastructure.school_repository import SectionRepository

    return SectionRepository(db).add(
        Section(
            school_id=school.id, name="ACAD ASSH 11-1", school_year="2025-2026", position=1
        )
    )


@pytest.fixture
def teacher(db, school) -> Profile:
    from api.identity.infrastructure.profile_repository import ProfileRepository

    return ProfileRepository(db).add(
        Profile(
            role=UserRole.subject_teacher,
            last_name="Dela Cruz",
            first_name="Maria",
            middle_initial="S",
            username="mdelacruz",
            email="mdelacruz@example.ph",
            school_id=school.id,
        )
    )


@pytest.fixture
def klass(db, section, learning_area, teacher) -> Class:
    from api.school.infrastructure.class_repository import ClassRepository

    return ClassRepository(db).add(
        Class(
            section_id=section.id,
            learning_area_id=learning_area.id,
            teacher_id=teacher.id,
            class_code="ASSH111-GENSCI",
            school_year="2025-2026",
        )
    )


@pytest.fixture
def students(db, school) -> list[Student]:
    from api.school.infrastructure.student_repository import StudentRepository

    return StudentRepository(db).add_all(
        [
            Student(school_id=school.id, student_no=f"2025-{n:04d}", full_name=name)
            for n, name in enumerate(
                ["Abad, Juan", "Bautista, Rosa", "Castro, Mark"], start=1
            )
        ]
    )


@pytest.fixture
def enrolled(db, section, students) -> list[Enrollment]:
    from api.school.infrastructure.student_repository import EnrollmentRepository

    return EnrollmentRepository(db).add_all(
        [
            Enrollment(student_id=student.id, section_id=section.id)
            for student in students
        ]
    )


@pytest.fixture
def assessment(db, klass) -> Assessment:
    """A 60-item term exam with a full answer key embedded."""
    from api.assessment.infrastructure.assessment_repository import AssessmentRepository

    return AssessmentRepository(db).add(
        Assessment(
            title="Term Exam - General Science",
            type=AssessmentType.term,
            class_id=klass.id,
            item_count=60,
            test_code="GENSCI-TERM-01",
            date=date(2026, 3, 14),
            answer_keys=[
                AnswerKey(item_no=item, correct_option="ABCDE"[item % 5])
                for item in range(1, 61)
            ],
        )
    )


def make_responses(key: dict[int, str], correct_up_to: int) -> list[Response]:
    """Answers that are right for the first `correct_up_to` items."""
    return [
        Response(
            item_no=item,
            marked_option=option if item <= correct_up_to else "E",
            is_correct=item <= correct_up_to,
        )
        for item, option in sorted(key.items())
    ]


def new_uuid() -> uuid.UUID:
    return uuid.uuid4()


# --------------------------------------------------------------------------- #
# The app over HTTP                                                            #
# --------------------------------------------------------------------------- #
# These used to live inside the smoke test, which meant every route-level test
# had to be written there or not at all - and so the feature folders that had
# no HTTP coverage stayed empty. They are here now so any folder can drive a
# real request.


@pytest.fixture
def mailbox():
    """Captures what would have been emailed, so a code can be read back."""
    from api.shared.infrastructure.mail import NullMailer

    return NullMailer()


@pytest.fixture
def client(monkeypatch, mailbox):
    """The real app, over its own in-process database, with mail captured.

    The rate limiter is off: these walk whole flows, several auth calls deep,
    against a budget meant for one person signing in. The limiter has its own
    tests in `Test_Platform/test_request_context.py`.

    `client.database` is that database, so a test can seed what the API has no
    endpoint to create - a school, a section - and then drive the rest over
    HTTP.
    """
    from fastapi.testclient import TestClient

    from api.shared.infrastructure.mongo import get_db
    from api.shared.interface.dependencies import get_storage
    from api.main import create_app
    from api.shared.infrastructure.storage import InMemoryObjectStore, StorageService

    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", False)

    database = mongomock.MongoClient(tz_aware=True)["esuri_http"]
    app = create_app()
    app.dependency_overrides[get_db] = lambda: database
    app.dependency_overrides[get_storage] = lambda: StorageService(InMemoryObjectStore())

    # The mailer is built inside the service, so it is replaced where it is
    # built rather than injected through the route.
    monkeypatch.setattr("api.identity.application.auth_service.build_mailer", lambda: mailbox)

    with TestClient(app) as started:
        started.database = database
        yield started


#: Long enough for the policy, with a digit and a symbol.
HTTP_PASSWORD = "a-long-enough-pass-1!"


@pytest.fixture
def api_school(client):
    """A school, department, subject and section inside the client's database.

    None of these have a create endpoint a teacher can reach - they are the
    school's published structure, set up by `scripts/seed.py` - so they are
    written directly. Everything a test goes on to do with them goes over HTTP.
    """
    from api.school.infrastructure.school_repository import (
        DepartmentRepository,
        LearningAreaRepository,
        SchoolRepository,
        SectionRepository,
    )

    db = client.database
    school = SchoolRepository(db).add(
        School(
            name="Paliparan III Senior High School",
            division="Dasmarinas City",
            cluster="Cluster VIII",
            school_year="2026-2027",
        )
    )
    department = DepartmentRepository(db).add(
        Department(school_id=school.id, code="SCIENCE", name="Science")
    )
    area = LearningAreaRepository(db).add(
        LearningArea(
            school_id=school.id,
            code="GENSCI",
            name="General Science",
            sheet_name="Gen Science",
            department_id=department.id,
        )
    )
    section = SectionRepository(db).add(
        Section(
            school_id=school.id,
            name="ACAD STEM 11-1",
            grade_level=11,
            school_year="2026-2027",
            position=1,
        )
    )
    return {
        "school": school,
        "department": department,
        "learning_area": area,
        "section": section,
    }


@pytest.fixture
def sign_up(client, mailbox):
    """Register an account over HTTP and confirm it. Returns its bearer token.

    Registration and confirmation are two steps on purpose - an account is
    unusable until the mailed code is accepted - so a test that only wants a
    signed-in caller would otherwise repeat both every time.
    """
    import re

    def _sign_up(**overrides) -> dict:
        payload = {
            "last_name": "Dela Cruz",
            "first_name": "Maria",
            "username": "Teacher_Maria",
            "email": "maria@deped.gov.ph",
            "password": HTTP_PASSWORD,
            "sex": "female",
            "role": "subject_teacher",
        }
        payload.update(overrides)

        created = client.post("/api/v1/auth/register", json=payload)
        assert created.status_code == 201, created.text

        match = re.search(r"\b(\d{6})\b", mailbox.sent[-1].text)
        assert match, f"no confirmation code in:\n{mailbox.sent[-1].text}"

        session = client.post(
            "/api/v1/auth/verify-code",
            json={"email": payload["email"], "code": match.group(1)},
        )
        assert session.status_code == 200, session.text
        body = session.json()
        return {
            "token": body["access_token"],
            "headers": {"Authorization": f"Bearer {body['access_token']}"},
            "profile": body["profile"],
            "password": payload["password"],
            "email": payload["email"],
        }

    return _sign_up


@pytest.fixture
def teacher_session(client, sign_up):
    """A confirmed subject teacher, ready to make requests."""
    return sign_up()


@pytest.fixture
def coordinator_session(client, api_school, sign_up):
    """A confirmed assessment coordinator - the only account that opens a term."""
    return sign_up(
        last_name="Gonzales",
        first_name="Eorico",
        username="Admin_Eorico",
        email="eorico@deped.gov.ph",
        role="administrator",
        admin_type="assessment_coordinator",
    )


@pytest.fixture
def open_term(client, coordinator_session):
    """An open term, created the way the coordinator would.

    A class belongs to a term, so nothing else in the system can be set up
    until this exists.
    """
    response = client.post(
        "/api/v1/terms",
        json={"school_year": "2026", "term_no": 1},
        headers=coordinator_session["headers"],
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def teacher_class(client, api_school, open_term, teacher_session):
    """A class the teacher owns, created over HTTP."""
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
    return response.json()
