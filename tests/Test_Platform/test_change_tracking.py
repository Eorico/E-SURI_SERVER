"""Entities record what they changed; `save` writes exactly that.

This is what lets a rule live on the entity - `term.close(by=...)` - without
the service listing the same fields again for the database.
"""

from __future__ import annotations

import uuid

import pytest

from api.school.domain.model import Term, TermStatus
from api.school.infrastructure.term_repository import TermRepository
from api.shared.domain.errors import (
    ConflictError,
    DomainError,
    NotFoundError,
    ValidationError,
)
from api.shared.interface.error_handlers import status_for


def _term(**overrides) -> Term:
    return Term(school_id=uuid.uuid4(), school_year="2026-2027", term_no=1, **overrides)


# --------------------------------------------------------------------------- #
# Tracking                                                                     #
# --------------------------------------------------------------------------- #
def test_a_new_entity_has_nothing_pending():
    assert _term().pending_changes == frozenset()


def test_setting_a_field_is_recorded():
    term = _term()
    term.term_no = 2
    assert term.pending_changes == {"term_no"}


def test_an_entity_read_back_starts_clean(db):
    terms = TermRepository(db)
    stored = terms.add(_term())

    assert terms.get(stored.id).pending_changes == frozenset()


# --------------------------------------------------------------------------- #
# Saving                                                                       #
# --------------------------------------------------------------------------- #
def test_save_writes_only_what_changed(db):
    terms = TermRepository(db)
    term = terms.add(_term())
    # Changed behind the entity's back, as another request might.
    db["terms"].update_one({"_id": str(term.id)}, {"$set": {"school_year": "2030-2031"}})

    term.close(by=uuid.uuid4())
    terms.save(term)

    stored = db["terms"].find_one({"_id": str(term.id)})
    assert stored["status"] == "closed"
    # Not overwritten with the stale copy this request held.
    assert stored["school_year"] == "2030-2031"


def test_save_clears_what_it_wrote(db):
    terms = TermRepository(db)
    term = terms.add(_term())
    term.close(by=uuid.uuid4())

    terms.save(term)

    assert term.pending_changes == frozenset()


def test_saving_with_nothing_changed_does_not_touch_the_database(db):
    terms = TermRepository(db)
    term = terms.add(_term())
    before = db["terms"].find_one({"_id": str(term.id)})["updated_at"]

    terms.save(term)

    assert db["terms"].find_one({"_id": str(term.id)})["updated_at"] == before


def test_update_is_set_then_save(db):
    terms = TermRepository(db)
    term = terms.add(_term())

    terms.update(term, status=TermStatus.closed)

    assert db["terms"].find_one({"_id": str(term.id)})["status"] == "closed"
    assert term.pending_changes == frozenset()


# --------------------------------------------------------------------------- #
# Errors and their HTTP status                                                 #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("error", "status"),
    [(NotFoundError("x"), 404), (ConflictError("x"), 409), (ValidationError("x"), 422),
     (DomainError("x"), 400)],
)
def test_each_error_is_answered_with_its_status(error, status):
    assert status_for(error) == status


def test_a_new_error_is_answered_like_its_parent():
    """Open for extension: nothing has to be added to the table for it."""

    class TermAlreadyClosed(ConflictError):
        pass

    assert status_for(TermAlreadyClosed("x")) == 409
