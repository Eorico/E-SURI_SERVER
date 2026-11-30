"""The role as the database stores it: both halves, in one field.

`administrator` on its own does not say what someone may do - the kind of
administrator does. So the stored role is the full name,
`administrator/assessment-coordinator`, and the kind is not kept a second time
inside `administrator_profile`.

The API is unchanged: it still sends `role` and `admin_type` separately, which
is what the client reads, plus `role_name` with the full form.
"""

from __future__ import annotations

import uuid

import pytest

from api.identity.domain.account import AdministratorProfile, CoordinatorAssignment, Profile
from api.identity.domain.roles import AdminType, RoleName, UserRole
from api.identity.infrastructure.profile_repository import ProfileRepository

STORED = {
    (UserRole.subject_teacher, None): "teacher/subject-teacher",
    (UserRole.subject_coordinator, None): "teacher/subject-coordinator",
    (UserRole.administrator, AdminType.assessment_coordinator): "administrator/assessment-coordinator",
    (UserRole.administrator, AdminType.master_teacher): "administrator/master-teacher",
    (UserRole.administrator, AdminType.school_head): "administrator/school-head",
}


def _profile(role: UserRole, kind: AdminType | None = None, **extra) -> Profile:
    details = None
    if kind is not None:
        details = AdministratorProfile(
            admin_type=kind,
            department_id=uuid.uuid4() if kind is AdminType.master_teacher else None,
        )
    assignment = (
        CoordinatorAssignment(learning_area_id=uuid.uuid4())
        if role is UserRole.subject_coordinator
        else None
    )
    return Profile(
        role=role,
        last_name="Teves",
        first_name="Danielle",
        administrator_profile=details,
        coordinator_assignment=assignment,
        **extra,
    )


# --------------------------------------------------------------------------- #
# The value object                                                             #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(("parts", "text"), list(STORED.items()))
def test_each_role_has_one_full_name(parts, text):
    assert str(RoleName(*parts)) == text


@pytest.mark.parametrize(("parts", "text"), list(STORED.items()))
def test_a_full_name_reads_back_to_its_parts(parts, text):
    assert RoleName.parse(text) == RoleName(*parts)


def test_an_administrator_without_a_kind_is_not_a_role_name():
    with pytest.raises(ValueError, match="assessment coordinator"):
        RoleName(UserRole.administrator)


def test_a_teacher_with_a_kind_is_not_a_role_name():
    with pytest.raises(ValueError):
        RoleName(UserRole.subject_teacher, AdminType.school_head)


def test_the_older_single_word_still_reads():
    assert RoleName.parse("subject_teacher") == RoleName(UserRole.subject_teacher)
    assert RoleName.parse(
        "administrator", legacy_kind=AdminType.school_head
    ) == RoleName(UserRole.administrator, AdminType.school_head)


def test_an_unknown_kind_is_refused():
    with pytest.raises(ValueError):
        RoleName.parse("administrator/principal")


def test_a_query_for_a_role_matches_every_kind_and_the_old_word():
    assert set(RoleName.all_for(UserRole.administrator)) == {
        "administrator/assessment-coordinator",
        "administrator/master-teacher",
        "administrator/school-head",
        "administrator",
    }


# --------------------------------------------------------------------------- #
# The document                                                                 #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(("parts", "text"), list(STORED.items()))
def test_a_profile_is_stored_with_its_full_role(parts, text):
    document = _profile(*parts).to_bson()

    assert document["role"] == text
    assert "admin_type" not in (document.get("administrator_profile") or {})


@pytest.mark.parametrize(("parts", "text"), list(STORED.items()))
def test_a_stored_profile_reads_back_the_same(parts, text):
    original = _profile(*parts)

    restored = Profile.model_validate(original.to_bson())

    assert (restored.role, restored.admin_type) == parts
    assert restored.department_id == original.department_id


def test_a_document_written_before_the_change_still_reads():
    """Records not yet migrated: plain role, kind inside the sub-document."""
    legacy = {
        "_id": str(uuid.uuid4()),
        "role": "administrator",
        "last_name": "Teves",
        "first_name": "Danielle",
        "administrator_profile": {"role": "administrator", "admin_type": "school_head"},
    }

    profile = Profile.model_validate(legacy)

    assert profile.admin_type is AdminType.school_head
    assert profile.to_bson()["role"] == "administrator/school-head"


# --------------------------------------------------------------------------- #
# Through the repository                                                       #
# --------------------------------------------------------------------------- #
def test_changing_the_kind_rewrites_the_stored_role(db):
    """An update to one half must rewrite the other, or they would disagree."""
    profiles = ProfileRepository(db)
    profile = profiles.add(_profile(UserRole.administrator, AdminType.school_head))

    profiles.update(
        profile,
        administrator_profile=AdministratorProfile(admin_type=AdminType.assessment_coordinator),
    )

    stored = db["users"].find_one({"_id": str(profile.id)})
    assert stored["role"] == "administrator/assessment-coordinator"


def test_finding_by_role_matches_the_full_names(db):
    profiles = ProfileRepository(db)
    head = profiles.add(_profile(UserRole.administrator, AdminType.school_head))
    profiles.add(_profile(UserRole.subject_teacher))

    found = profiles.by_role(UserRole.administrator)

    assert [p.id for p in found] == [head.id]


def test_finding_by_role_still_matches_unmigrated_records(db):
    db["users"].insert_one(
        {
            "_id": str(uuid.uuid4()),
            "role": "subject_teacher",
            "last_name": "Cruz",
            "first_name": "Maria",
        }
    )

    assert len(ProfileRepository(db).by_role(UserRole.subject_teacher)) == 1


def test_the_api_sends_the_full_name_beside_the_parts(client, coordinator_session):
    profile = client.get("/api/v1/auth/me", headers=coordinator_session["headers"]).json()

    assert profile["role"] == "administrator"
    assert profile["admin_type"] == "assessment_coordinator"
    assert profile["role_name"] == "administrator/assessment-coordinator"


def test_the_migration_rewrites_old_records_once(db):
    """Old form in, new form out - and a second run changes nothing."""
    user_id = str(uuid.uuid4())
    db["users"].insert_one(
        {
            "_id": user_id,
            "role": "administrator",
            "last_name": "Teves",
            "first_name": "Danielle",
            "administrator_profile": {"role": "administrator", "admin_type": "assessment_coordinator"},
        }
    )
    profiles = ProfileRepository(db)

    assert profiles.rewrite_stored_roles() == 1
    assert profiles.rewrite_stored_roles() == 0

    stored = db["users"].find_one({"_id": user_id})
    assert stored["role"] == "administrator/assessment-coordinator"
    # Neither the kind nor the old role is repeated inside the sub-document.
    assert "admin_type" not in stored["administrator_profile"]
    assert "role" not in stored["administrator_profile"]
