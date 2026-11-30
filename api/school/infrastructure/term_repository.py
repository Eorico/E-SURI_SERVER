"""Terms — the assessment cycle everything else hangs off.

A class belongs to a term, and assessments, submissions and reports belong to
a class, so the term is what separates one cycle's data from the next. Nothing
is deleted when a term closes; it stops being the one new work lands in.
"""

from __future__ import annotations

import uuid

from pymongo import ASCENDING, DESCENDING

from api.school.domain.model import Term, TermStatus
from api.shared.infrastructure.cache import cached
from api.shared.infrastructure.repository import MongoRepository


class TermRepository(MongoRepository[Term]):
    model = Term

    @cached()
    def active(self, school_id: uuid.UUID) -> Term | None:
        """The one term currently open, if there is one.

        At most one term is open at a time - `open_term` closes the previous
        one in the same call - so this is a single document rather than a
        list. There may be none: before the first term is opened, and after
        the last is closed.
        """
        return self.first(school_id=school_id, status=TermStatus.open)

    def for_school(self, school_id: uuid.UUID) -> list[Term]:
        """Every term, newest first: current cycle at the top, history below."""
        return self.find(
            {"school_id": school_id},
            sort=[("school_year", DESCENDING), ("term_no", DESCENDING)],
        )

    def in_year(self, school_id: uuid.UUID, school_year: str) -> list[Term]:
        return self.find(
            {"school_id": school_id, "school_year": school_year},
            sort=[("term_no", ASCENDING)],
        )

    def by_year_and_number(
        self, school_id: uuid.UUID, school_year: str, term_no: int
    ) -> Term | None:
        """The pairing the unique index is keyed on."""
        return self.first(school_id=school_id, school_year=school_year, term_no=term_no)
