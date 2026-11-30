"""Opening and closing a term, and the school-year shorthand.

Typing "2026" has to become "2026-2027": that is how a school year is written
on every DepEd form, and asking someone to type both halves is how one ends up
stored as "2026-2026".
"""

from __future__ import annotations

import pytest

from api.school.application.term_service import TermService, normalise_school_year
from api.school.domain.model import TermStatus
from api.school.infrastructure.class_repository import ClassRepository
from api.school.infrastructure.school_repository import SchoolRepository
from api.school.infrastructure.term_repository import TermRepository
from api.shared.domain.errors import ConflictError, ValidationError


@pytest.fixture
def service(db, school) -> TermService:
    return TermService(
        terms=TermRepository(db),
        schools=SchoolRepository(db),
        classes=ClassRepository(db),
    )


# --------------------------------------------------------------------------- #
# The shorthand                                                                #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "typed, expected",
    [
        ("2026", "2026-2027"),
        ("  2026  ", "2026-2027"),
        ("2026-2027", "2026-2027"),
        ("2026 - 2027", "2026-2027"),
        ("2026/2027", "2026-2027"),
        # An en dash, which is what a word processor turns a hyphen into.
        ("2026–2027", "2026-2027"),
        ("2099", "2099-2100"),
    ],
)
def test_a_typed_year_becomes_a_school_year(typed, expected):
    assert normalise_school_year(typed) == expected


@pytest.mark.parametrize("typed", ["", "   ", "26", "twenty twenty six", "2026-2028", "2026-2026"])
def test_what_is_not_a_school_year_is_refused(typed):
    with pytest.raises(ValidationError):
        normalise_school_year(typed)


def test_a_year_nobody_is_teaching_is_refused():
    """A four-digit typo is still four digits; the range is what catches it."""
    with pytest.raises(ValidationError):
        normalise_school_year("1026")


# --------------------------------------------------------------------------- #
# Opening and closing                                                          #
# --------------------------------------------------------------------------- #
def test_opening_a_term_stores_the_derived_year(service, teacher):
    term = service.open_term(school_year="2026", term_no=1, opened_by=teacher.id)

    assert term.school_year == "2026-2027"
    assert term.status is TermStatus.open
    assert term.opened_at is not None
    assert term.label == "Term 1 · 2026-2027"


def test_opening_a_second_term_closes_the_first(service, teacher):
    """Two open terms would make "which term is this scan in?" ambiguous."""
    first = service.open_term(school_year="2026", term_no=1, opened_by=teacher.id)
    second = service.open_term(school_year="2026", term_no=2, opened_by=teacher.id)

    assert service.get(first.id).status is TermStatus.closed
    assert second.status is TermStatus.open
    assert service.active().id == second.id


def test_the_same_term_cannot_be_opened_twice(service, teacher):
    service.open_term(school_year="2026", term_no=1, opened_by=teacher.id)

    with pytest.raises(ConflictError):
        service.open_term(school_year="2026-2027", term_no=1, opened_by=teacher.id)


def test_a_term_number_outside_the_year_is_refused(service, teacher):
    with pytest.raises(ValidationError):
        service.open_term(school_year="2026", term_no=9, opened_by=teacher.id)


def test_closing_a_term_records_who_and_when(service, teacher):
    term = service.open_term(school_year="2026", term_no=1, opened_by=teacher.id)

    closed = service.close_term(term_id=term.id, closed_by=teacher.id)

    assert closed.status is TermStatus.closed
    assert closed.closed_at is not None
    assert closed.closed_by == teacher.id
    assert service.active() is None


def test_a_closed_term_cannot_be_closed_again(service, teacher):
    term = service.open_term(school_year="2026", term_no=1, opened_by=teacher.id)
    service.close_term(term_id=term.id, closed_by=teacher.id)

    with pytest.raises(ConflictError):
        service.close_term(term_id=term.id, closed_by=teacher.id)


def test_a_term_closed_too_early_can_be_reopened(service, teacher):
    term = service.open_term(school_year="2026", term_no=1, opened_by=teacher.id)
    service.close_term(term_id=term.id, closed_by=teacher.id)

    reopened = service.reopen_term(term_id=term.id, reopened_by=teacher.id)

    assert reopened.status is TermStatus.open
    assert reopened.closed_at is None
    assert service.active().id == term.id


def test_reopening_closes_whatever_was_open(service, teacher):
    first = service.open_term(school_year="2026", term_no=1, opened_by=teacher.id)
    second = service.open_term(school_year="2026", term_no=2, opened_by=teacher.id)

    service.reopen_term(term_id=first.id, reopened_by=teacher.id)

    assert service.get(second.id).status is TermStatus.closed
    assert service.active().id == first.id


# --------------------------------------------------------------------------- #
# The history a new term must not disturb                                      #
# --------------------------------------------------------------------------- #
def test_last_terms_data_survives_opening_the_next_one(db, service, teacher, klass):
    """The whole point of a term: the new one is empty, the old one is intact."""
    first = service.open_term(school_year="2026", term_no=1, opened_by=teacher.id)
    ClassRepository(db).update(klass, term_id=first.id)

    second = service.open_term(school_year="2026", term_no=2, opened_by=teacher.id)

    counts = service.class_counts([first.id, second.id])
    assert counts.get(first.id) == 1
    assert counts.get(second.id, 0) == 0


def test_terms_are_listed_newest_first(service, teacher):
    service.open_term(school_year="2025", term_no=1, opened_by=teacher.id)
    service.open_term(school_year="2026", term_no=1, opened_by=teacher.id)
    service.open_term(school_year="2026", term_no=2, opened_by=teacher.id)

    labels = [term.label for term in service.list()]

    assert labels == [
        "Term 2 · 2026-2027",
        "Term 1 · 2026-2027",
        "Term 1 · 2025-2026",
    ]
