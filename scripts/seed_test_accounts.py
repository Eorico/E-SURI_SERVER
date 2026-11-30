"""Create one ready-to-use account for every role, for testing.

    python scripts/seed_test_accounts.py

Five accounts, all confirmed on creation so none of them waits on a mailed
code: a subject teacher, a subject coordinator, and the three kinds of
administrator. Signing in as each is the only way to see that the three
administrator dashboards really do differ.

Re-runnable. An account that already exists is left alone and reported, so
running this twice does not reset a password someone is mid-test with.

    --password  one password for all five (default below)
    --prefix    change the email prefix, to keep two sets apart
    --drop      delete the accounts this script creates, then stop

NOT FOR A REAL DEPLOYMENT. Every password here is identical, published in this
file, and the accounts skip the confirmation step that proves someone owns the
address they registered. `scripts/bootstrap_admin.py` is the one to use on a
server people actually sign in to: it prompts for a password instead of taking
one from a command line, and creates exactly one account.
"""

from __future__ import annotations

import argparse
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from api.shared.infrastructure.config import settings
from api.shared.infrastructure.mongo import get_database, ping
from api.identity.domain.roles import AdminType, UserRole
from api.identity.infrastructure.session_repository import EmailTokenRepository, SessionRepository
from api.identity.infrastructure.profile_repository import (
    CoordinatorAssignmentRepository,
    ProfileRepository,
)
from api.school.infrastructure.school_repository import LearningAreaRepository, SchoolRepository
from api.identity.application.auth_service import AuthService
from api.identity.infrastructure.auth_gateway import MongoAuthGateway

#: Twelve characters with a digit and a symbol, which is what the password
#: policy asks for. Shared by all five on purpose - this is a test fixture.
DEFAULT_PASSWORD = "EsuriTest_2026"

DEFAULT_PREFIX = "test"


@dataclass(frozen=True)
class TestAccount:
    """One account to create.

    `username` is deliberately mixed-case: the point of several of these is to
    confirm the name is stored the way it was typed rather than folded.
    """

    key: str
    username: str
    last_name: str
    first_name: str
    role: UserRole
    admin_type: AdminType | None = None
    #: Subject code, for the coordinator. A coordinator must hold one.
    learning_area: str | None = None
    #: Department code, for the master teacher. They oversee exactly one.
    department: str | None = None
    lands_on: str = "/teacher"


ACCOUNTS: tuple[TestAccount, ...] = (
    TestAccount(
        key="teacher",
        username="Teacher_Maria",
        last_name="Dela Cruz",
        first_name="Maria",
        role=UserRole.subject_teacher,
        lands_on="/teacher",
    ),
    TestAccount(
        key="coordinator",
        username="Coord_Jose",
        last_name="Rizal",
        first_name="Jose",
        role=UserRole.subject_coordinator,
        learning_area="GENSCI",
        lands_on="/advisory",
    ),
    TestAccount(
        key="assessment",
        # Not "Admin_Eorico": that username is a real administrator's account.
        username="Test_Assessment",
        last_name="Dizon",
        first_name="Carmela",
        role=UserRole.administrator,
        admin_type=AdminType.assessment_coordinator,
        lands_on="/coordinator",
    ),
    TestAccount(
        key="master",
        username="Master_Ana",
        last_name="Bonifacio",
        first_name="Ana",
        role=UserRole.administrator,
        admin_type=AdminType.master_teacher,
        department="SCIENCE",
        lands_on="/department",
    ),
    TestAccount(
        key="head",
        username="Head_Ramon",
        last_name="Magsaysay",
        first_name="Ramon",
        role=UserRole.administrator,
        admin_type=AdminType.school_head,
        lands_on="/school",
    ),
)


def email_for(account: TestAccount, prefix: str) -> str:
    return f"{prefix}.{account.key}@paliparan3.deped.gov.ph"


def describe(account: TestAccount) -> str:
    if account.admin_type is not None:
        label = account.admin_type.value.replace("_", " ").title()
        if account.department:
            label = f"{label} ({account.department})"
        return label
    label = account.role.value.replace("_", " ").title()
    if account.learning_area:
        label = f"{label} ({account.learning_area})"
    return label


def build_service(db) -> AuthService:
    profiles = ProfileRepository(db)
    return AuthService(
        gateway=MongoAuthGateway(
            profiles=profiles,
            sessions=SessionRepository(db),
            email_tokens=EmailTokenRepository(db),
        ),
        profiles=profiles,
        schools=SchoolRepository(db),
        learning_areas=LearningAreaRepository(db),
        assignments=CoordinatorAssignmentRepository(db),
    )


def lookup_code(db, collection: str, code: str, school_id) -> uuid.UUID:
    """Resolve a department or subject code to its id."""
    found = db[collection].find_one(
        {"code": code, "school_id": str(school_id) if school_id else None}
    )
    if found is None:
        found = db[collection].find_one({"code": code})
    if found is None:
        known = sorted(doc.get("code", "?") for doc in db[collection].find({}, {"code": 1}))
        sys.exit(
            f"No {collection[:-1]} with code {code!r}. "
            f"Known: {', '.join(known) or 'none - run scripts/seed.py first'}"
        )
    return uuid.UUID(str(found["_id"]))


def drop(db, prefix: str) -> int:
    profiles = ProfileRepository(db)
    removed = 0
    for account in ACCOUNTS:
        existing = profiles.by_email(email_for(account, prefix))
        if existing is None:
            continue
        for name in db.list_collection_names():
            if name != "users":
                db[name].delete_many({"user_id": str(existing.id)})
        db["users"].delete_one({"_id": str(existing.id)})
        removed += 1
        print(f"  removed {account.username}")
    print(f"\n{removed} account(s) removed.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a test account for every role.")
    parser.add_argument("--password", default=DEFAULT_PASSWORD)
    parser.add_argument("--prefix", default=DEFAULT_PREFIX, help="Email prefix")
    parser.add_argument("--drop", action="store_true", help="Delete these accounts and stop")
    args = parser.parse_args()

    if not settings.MONGODB_URI:
        sys.exit("MONGODB_URI is not set. Configure backend/.env, then run scripts/doctor.py.")
    if len(settings.JWT_SECRET) < 32:
        sys.exit("JWT_SECRET is not set, or is too short. No token could be signed.")

    try:
        ping()
    except Exception as exc:
        sys.exit(f"Cannot reach the cluster: {exc}\nRun scripts/doctor.py for the usual causes.")

    db = get_database()
    if args.drop:
        return drop(db, args.prefix)

    profiles = ProfileRepository(db)
    schools = SchoolRepository(db)
    school = schools.current()
    if school is None:
        sys.exit("No school yet. Run scripts/seed.py first - it creates the school and subjects.")

    service = build_service(db)
    rows: list[tuple[str, str, str, str]] = []

    for account in ACCOUNTS:
        email = email_for(account, args.prefix)

        if profiles.by_email(email) is not None:
            rows.append((account.username, email, describe(account), "already exists"))
            continue
        if profiles.by_username(account.username) is not None:
            rows.append((account.username, email, describe(account), "username taken"))
            continue

        learning_area_id = (
            lookup_code(db, "learning_areas", account.learning_area, school.id)
            if account.learning_area
            else None
        )
        department_id = (
            lookup_code(db, "departments", account.department, school.id)
            if account.department
            else None
        )

        service.register(
            last_name=account.last_name,
            first_name=account.first_name,
            middle_initial=None,
            suffix=None,
            username=account.username,
            email=email,
            password=args.password,
            role=account.role,
            school_id=school.id,
            learning_area_id=learning_area_id,
            admin_type=account.admin_type,
            department_id=department_id,
            # The whole point: a test account that waits on a mailed code is
            # not a test account. `bootstrap_admin.py` makes the same choice
            # for the same reason, and nothing else in the system does.
            require_confirmation=False,
        )
        rows.append((account.username, email, describe(account), "created"))

    width = max(len(row[0]) for row in rows)
    mail_width = max(len(row[1]) for row in rows)
    print()
    for username, email, role, status in rows:
        print(f"  {username:<{width}}  {email:<{mail_width}}  {role:<32}  {status}")

    print(f"\n  password for all five: {args.password}")
    print("\n  Each signs in on the page for its role:")
    for account in ACCOUNTS:
        identifier = account.username if account.admin_type else email_for(account, args.prefix)
        print(f"    {describe(account):<32} {identifier:<24} -> {account.lands_on}")
    print("\n  Administrators sign in by username; the other two by email.")
    print("  Remove them again with:  python scripts/seed_test_accounts.py --drop")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
