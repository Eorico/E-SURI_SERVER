"""The term document's own rules.

`Test_Terms/test_term_service.py` covers opening and closing a term. These are
narrower: what a `Term` will and will not accept, and the field on `Class` that
is what stops last term's roster following a teacher into this one.
"""

from __future__ import annotations

import uuid

import pytest

from api.identity.domain.roles import AdminType, UserRole
from api.school.domain.model import Class, Term, TermStatus
from db import seed_data


# --------------------------------------------------------------------------- #
# Terms                                                                      #
# --------------------------------------------------------------------------- #
def test_a_class_belongs_to_a_term_not_just_a_year():
    """What stops last term's roster following a teacher into this one."""
    assert "term_id" in Class.model_fields


def test_a_term_is_open_or_closed():
    assert [status.value for status in TermStatus] == ["open", "closed"]


def test_a_term_opens_open():
    term = Term(school_id=uuid.uuid4(), school_year="2026-2027", term_no=1)
    assert term.status is TermStatus.open


def test_a_term_number_cannot_be_nonsense():
    """Was `CHECK (term_no between 1 and 4)`."""
    for term_no in (0, 5, 7, -1):
        with pytest.raises(Exception):
            Term(school_id=uuid.uuid4(), school_year="2026-2027", term_no=term_no)


def test_a_term_reads_as_a_label():
    term = Term(school_id=uuid.uuid4(), school_year="2026-2027", term_no=2)
    assert term.label == "Term 2 · 2026-2027"
