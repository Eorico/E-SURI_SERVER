"""Opening and closing a term.

Only an assessment coordinator reaches any of this. Opening a term is what
makes the system usable - a class cannot be created without one - and closing
it is what makes a cycle final.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

from api.school.domain.model import Term, TermStatus
from api.school.infrastructure.class_repository import ClassRepository
from api.school.infrastructure.school_repository import SchoolRepository
from api.school.infrastructure.term_repository import TermRepository
from api.shared.domain.errors import ConflictError, NotFoundError, ValidationError
from api.shared.infrastructure.logging import get_logger

logger = get_logger(__name__)

#: DepEd runs two semesters in senior high; the model allows up to four so a
#: school running quarters is not blocked by us.
MAX_TERMS_PER_YEAR = 4

#: Reject a year that is obviously a typo rather than storing "0025-0026".
MIN_YEAR = 2000
MAX_YEAR = 2100

_FULL_YEAR = re.compile(r"^(\d{4})\s*[-–/]\s*(\d{4})$")
_START_YEAR = re.compile(r"^(\d{4})$")


def normalise_school_year(value: str) -> str:
    """Turn what someone typed into a DepEd school year.

    Typing the start year is how people say it out loud - "twenty twenty-six"
    - so "2026" becomes "2026-2027" and nobody has to type the second half or
    get the dash right. A full range is accepted as typed, provided the two
    years really are consecutive: "2026-2028" is a mistake worth catching at
    the point it is made rather than discovering it on a report a term later.

    >>> normalise_school_year("2026")
    '2026-2027'
    >>> normalise_school_year(" 2026 - 2027 ")
    '2026-2027'
    """
    text = (value or "").strip()
    if not text:
        raise ValidationError("Enter a school year, for example 2026.")

    if match := _START_YEAR.match(text):
        start = int(match.group(1))
        _check_range(start)
        return f"{start}-{start + 1}"

    if match := _FULL_YEAR.match(text):
        start, end = int(match.group(1)), int(match.group(2))
        _check_range(start)
        if end != start + 1:
            raise ValidationError(
                f"A school year runs over two consecutive years, so {start} pairs "
                f"with {start + 1}, not {end}."
            )
        return f"{start}-{end}"

    raise ValidationError("Enter the starting year, for example 2026, or a range like 2026-2027.")


def _check_range(start: int) -> None:
    if not MIN_YEAR <= start <= MAX_YEAR:
        raise ValidationError(f"A school year starting {start} is not a year anyone is teaching.")


class TermService:
    def __init__(
        self,
        terms: TermRepository,
        schools: SchoolRepository,
        classes: ClassRepository | None = None,
    ) -> None:
        self.terms = terms
        self.schools = schools
        self.classes = classes

    def _school_id(self) -> uuid.UUID:
        school = self.schools.current()
        if school is None:
            raise NotFoundError("No school has been set up yet.")
        return school.id

    def list(self) -> list[Term]:
        return self.terms.for_school(self._school_id())

    def active(self) -> Term | None:
        return self.terms.active(self._school_id())

    def get(self, term_id: uuid.UUID) -> Term:
        term = self.terms.get(term_id)
        if term is None or term.school_id != self._school_id():
            raise NotFoundError("That term does not exist.")
        return term

    def preview_school_year(self, raw: str) -> str:
        """What the year will be stored as, without creating anything."""
        return normalise_school_year(raw)

    def open_term(self, *, school_year: str, term_no: int, opened_by: uuid.UUID) -> Term:
        """Open a term, closing whichever one was open.

        Two open terms would make "which term does this scan belong to?"
        ambiguous, and every answer downstream with it, so the previous one is
        closed here rather than left to a second request that might not come.
        """
        school_id = self._school_id()
        year = normalise_school_year(school_year)

        if not 1 <= term_no <= MAX_TERMS_PER_YEAR:
            raise ValidationError(f"A term number runs from 1 to {MAX_TERMS_PER_YEAR}.")

        if self.terms.by_year_and_number(school_id, year, term_no) is not None:
            raise ConflictError(f"Term {term_no} of {year} already exists.")

        now = datetime.now(timezone.utc)
        previous = self.terms.active(school_id)
        if previous is not None:
            self.terms.update(
                previous, status=TermStatus.closed, closed_at=now, closed_by=opened_by
            )
            logger.info(
                "term_closed_on_open",
                extra={"term_id": str(previous.id), "label": previous.label},
            )

        term = self.terms.add(
            Term(
                school_id=school_id,
                school_year=year,
                term_no=term_no,
                status=TermStatus.open,
                opened_at=now,
            )
        )
        logger.info("term_opened", extra={"term_id": str(term.id), "label": term.label})
        return term

    def close_term(self, *, term_id: uuid.UUID, closed_by: uuid.UUID) -> Term:
        term = self.get(term_id)
        if term.status is TermStatus.closed:
            raise ConflictError("That term is already closed.")

        closed = self.terms.update(
            term,
            status=TermStatus.closed,
            closed_at=datetime.now(timezone.utc),
            closed_by=closed_by,
        )
        logger.info("term_closed", extra={"term_id": str(term.id), "label": term.label})
        return closed

    def reopen_term(self, *, term_id: uuid.UUID, reopened_by: uuid.UUID) -> Term:
        """Undo a close.

        A term closed a day early, with a section still unscanned, otherwise
        leaves no way back. Whatever was open is closed first, for the same
        reason `open_term` does it.
        """
        term = self.get(term_id)
        if term.status is TermStatus.open:
            raise ConflictError("That term is already open.")

        current = self.terms.active(term.school_id)
        if current is not None and current.id != term.id:
            self.terms.update(
                current,
                status=TermStatus.closed,
                closed_at=datetime.now(timezone.utc),
                closed_by=reopened_by,
            )

        reopened = self.terms.update(term, status=TermStatus.open, closed_at=None, closed_by=None)
        logger.info("term_reopened", extra={"term_id": str(term.id), "label": term.label})
        return reopened

    def class_counts(self, term_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        """How many classes each term holds.

        One grouped query rather than one per term: the term list is the first
        thing the coordinator's dashboard draws, and a count per row would
        make it N+1 on the slowest screen in the system to load.
        """
        if not term_ids or self.classes is None:
            return {}

        rows = self.classes.collection.aggregate(
            [
                {"$match": {"term_id": {"$in": [str(tid) for tid in term_ids]}}},
                {"$group": {"_id": "$term_id", "count": {"$sum": 1}}},
            ]
        )
        return {uuid.UUID(str(row["_id"])): row["count"] for row in rows if row["_id"]}
