"""Departments and learning areas - the shape of the school.

A subject reports under a department, and a master teacher is scoped to
exactly one of them, so the pairing is what decides whose reports reach whom.
These assert the seeded structure and the rule that only a master teacher
carries a department.
"""

from __future__ import annotations

import uuid

import pytest

from api.identity.domain.account import AdministratorProfile
from api.identity.domain.roles import AdminType, UserRole
from api.school.domain.model import LearningArea, TermStatus
from db import seed_data


# --------------------------------------------------------------------------- #
# Departments                                                                #
# --------------------------------------------------------------------------- #
def test_a_subject_belongs_to_a_department():
    """A master teacher's reports are filtered by it."""
    assert "department_id" in LearningArea.model_fields


def test_a_subject_may_wait_to_be_placed():
    """A school can add a subject before deciding where it sits."""
    area = LearningArea(
        school_id=uuid.uuid4(), code="NEW", name="New Subject", sheet_name="New"
    )
    assert area.department_id is None


def test_the_five_departments_are_seeded():
    codes = {code for code, _ in seed_data.DEPARTMENTS}
    assert codes == {"SOCSCI", "MATHPE", "TECHPRO", "SCIENCE", "COMMARTS"}


def test_every_seeded_subject_is_placed_in_a_real_department():
    """An unplaced subject is invisible to the master teacher who owns it."""
    codes = {code for code, _ in seed_data.DEPARTMENTS}
    for subject_code, _, _, department in seed_data.LEARNING_AREAS:
        assert department in codes, f"{subject_code} names an unknown department {department!r}"


def test_only_a_master_teacher_carries_a_department():
    """Was a CHECK constraint pairing the two columns.

    An assessment coordinator and a school head both see the whole school, so
    there is nothing to scope them to.
    """
    with pytest.raises(Exception):
        AdministratorProfile(admin_type=AdminType.master_teacher)

    for kind in (AdminType.assessment_coordinator, AdminType.school_head):
        with pytest.raises(Exception):
            AdministratorProfile(admin_type=kind, department_id=uuid.uuid4())
