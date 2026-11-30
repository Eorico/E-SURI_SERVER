"""A username keeps the case it was typed in, and still matches without it.

Registration used to fold the name to lowercase, so an account created as
"Admin_Eorico" was shown back as "admin_eorico" on every screen. Keeping the
case means uniqueness and sign-in can no longer rely on the stored string, so
both run off a derived lowercase key.
"""

from __future__ import annotations

import pytest
from pymongo.errors import DuplicateKeyError

from api.identity.domain.account import AdministratorProfile, Profile
from api.identity.domain.roles import AdminType, UserRole
from api.identity.infrastructure.profile_repository import ProfileRepository
from api.shared.infrastructure.indexes import ensure_indexes


def _profile(username: str, email: str, school_id) -> Profile:
    return Profile(
        role=UserRole.administrator,
        last_name="Gonzales",
        first_name="Eorico",
        username=username,
        email=email,
        school_id=school_id,
        administrator_profile=AdministratorProfile(admin_type=AdminType.assessment_coordinator),
    )


def test_the_name_is_stored_exactly_as_typed(db, school):
    saved = ProfileRepository(db).add(
        _profile("Admin_Eorico", "eorico@example.ph", school.id)
    )

    assert saved.username == "Admin_Eorico"


def test_the_lookup_key_is_derived_and_lowercase(db, school):
    saved = ProfileRepository(db).add(
        _profile("Admin_Eorico", "eorico@example.ph", school.id)
    )

    assert saved.username_key == "admin_eorico"


@pytest.mark.parametrize("typed", ["Admin_Eorico", "admin_eorico", "ADMIN_EORICO", "AdMiN_eOrIcO"])
def test_sign_in_finds_the_account_whatever_case_is_typed(db, school, typed):
    profiles = ProfileRepository(db)
    profiles.add(_profile("Admin_Eorico", "eorico@example.ph", school.id))

    found = profiles.by_username(typed)

    assert found is not None
    # And what comes back is still the form they chose.
    assert found.username == "Admin_Eorico"


def test_surrounding_space_does_not_make_a_different_account(db, school):
    profiles = ProfileRepository(db)
    profiles.add(_profile("Admin_Eorico", "eorico@example.ph", school.id))

    assert profiles.by_username("  Admin_Eorico  ") is not None


def test_two_names_differing_only_in_case_cannot_both_exist(db, school):
    """Otherwise sign-in would be ambiguous between two real accounts."""
    ensure_indexes(db)
    profiles = ProfileRepository(db)
    profiles.add(_profile("Admin_Eorico", "first@example.ph", school.id))

    with pytest.raises(DuplicateKeyError):
        profiles.add(_profile("admin_eorico", "second@example.ph", school.id))


def test_a_teacher_without_a_username_gets_no_key(db, school):
    """Teachers sign in by email and hold no username.

    The key must be absent rather than empty, because the unique index is
    partial on `{"username_key": {"$type": "string"}}` - an empty string is a
    string, so every username-less teacher after the first would be refused.

    That the index is declared partial is asserted in `test_mongo_integration`;
    it cannot be exercised here, because mongomock does not carry
    `partialFilterExpression` through `create_indexes` and so treats the index
    as plainly unique.
    """
    saved = ProfileRepository(db).add(
        Profile(
            role=UserRole.subject_teacher,
            last_name="Dela Cruz",
            first_name="Maria",
            email="maria@example.ph",
            school_id=school.id,
        )
    )

    assert saved.username is None
    assert saved.username_key is None
