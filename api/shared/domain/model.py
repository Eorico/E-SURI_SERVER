"""MongoDB documents for IMECAR / E-SURI.

Shapes follow `docs/REQUIREMENTS.md`: EQWART is organised as learning area x
section, so a `Class` is the pairing of the two for one term.

Three decisions shape this file, and the rest follows from them.

**Attribute names are unchanged.** The interface schemas build every response straight off
these objects (`from_attributes=True`), and services read `.student.full_name`
and `.class_.section`. Keeping the names means the DTOs, all ten route modules
and the whole frontend needed no edit for this migration.

**What is only ever read with its parent is embedded.** Five tables became
sub-documents: a submission's 60 responses, an assessment's answer key, a
report's five least-mastered competencies, and the two role tables that hung
off a profile. Each was a join on a path that is walked constantly, and each is
bounded - 60 responses is nowhere near the 16MB document ceiling. Embedding
them is what removes the N+1s rather than papering over them: loading a
submission with its responses is now one read, and so is resolving a caller's
role, which used to cost three.

**What is queried on its own stays its own collection.** A section is listed,
searched and reported on without its school; a student exists apart from any
one enrolment. Those are referenced by id, and `$lookup` fills the
**hydration slots** below - fields like `Submission.student`, marked
`exclude=True` so they are never written back. They are how `.student.id` kept
working after the relationships went away.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any, ClassVar, Iterable

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, model_validator


def utcnow() -> datetime:
    """Timezone-aware now, so stored times are never ambiguous."""
    return datetime.now(timezone.utc)


class Doc(BaseModel):
    """A document with an id.

    The id is the BSON `_id`, so there is no second identifier and no extra
    index. It stays a `uuid.UUID` rather than becoming an `ObjectId`: the client
    reads these ids out of the API and the DTOs are typed on them, so changing
    the type would have reached every route signature.
    """

    model_config = ConfigDict(
        populate_by_name=True,
        extra="ignore",
        arbitrary_types_allowed=True,
        validate_assignment=False,
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, alias="_id")

    @model_validator(mode="before")
    @classmethod
    def _utc_on_naive_datetimes(cls, data: Any) -> Any:
        """Attach UTC to any naive datetime coming out of the database.

        `tz_aware=True` on the client already does this, so normally there is
        nothing to do. It is repeated here because a document read through a
        client built without that flag would otherwise carry naive times, and
        the failure surfaces as a `TypeError` deep inside an expiry check
        rather than anywhere near the connection that caused it.
        """
        return utc_naive(data) if isinstance(data, dict) else data

    def to_bson(self) -> dict[str, Any]:
        """The document as PyMongo should store it.

        `by_alias` is what puts the id under `_id`; `exclude_none=False` keeps
        explicit nulls, because a field cleared by a teacher must overwrite the
        old value rather than silently keep it.
        """
        return bson_safe(self.model_dump(by_alias=True, exclude_none=False))

    def to_changes(self) -> dict[str, Any]:
        """The document as a `$set` payload - everything but the id."""
        payload = self.to_bson()
        payload.pop("_id", None)
        return payload

    #: Stored fields worked out from other fields. Changing a key rewrites the
    #: fields listed against it as well, so an update can never store one
    #: half of a pair - a new role beside the old kind of administrator.
    derived_fields: ClassVar[dict[str, tuple[str, ...]]] = {}

    def changes_payload(self, fields: Iterable[str]) -> dict[str, Any]:
        """The stored form of some fields, plus whatever is derived from them.

        Built from `to_bson`, so a partial update writes exactly what a full
        insert would have written for those fields - one encoding, not two.
        """
        names = set(fields)
        for field in list(names):
            names.update(self.derived_fields.get(field, ()))
        stored = self.to_changes()
        return {name: stored[name] for name in names if name in stored}

    # --- change tracking --------------------------------------------------
    #
    # An entity changes itself - `term.close(by=...)`, `submission.approve(...)`
    # - and the repository's `save` writes exactly the fields it changed. That
    # is what lets the rules live on the entity rather than in whichever
    # service happens to set the fields, without the service having to list
    # them a second time for the database.
    _changed: set[str] = PrivateAttr(default_factory=set)

    def __setattr__(self, name: str, value: Any) -> None:
        super().__setattr__(name, value)
        if name in type(self).model_fields:
            self._changed.add(name)

    @property
    def pending_changes(self) -> frozenset[str]:
        """Fields set since the entity was read, built or last saved."""
        return frozenset(self._changed)

    def mark_saved(self) -> None:
        self._changed.clear()


class TimestampedDoc(Doc):
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


def bson_safe(value: Any) -> Any:
    """Convert what BSON should not store as it stands.

    Two kinds need it.

    **`date`.** BSON has a datetime type and no date type, so a bare `date` -
    an assessment's date is one - raises on insert. It is widened to midnight
    UTC here and narrowed back by the validators below, so callers go on using
    `date` and never see the difference.

    **`uuid.UUID`.** Stored as its 36-character string rather than as BSON
    binary subtype 4. Two reasons, in order of how much they matter:

    * The test suite runs against `mongomock`, which refuses a custom
      `uuidRepresentation` outright - so binary ids would mean the entire data
      layer shipped with no automated test behind it. That is a worse trade
      than twenty bytes per document.
    * Ids are legible in the Atlas console. This system gets administered by
      hand - a profile deleted directly in the provider's UI is already part of
      its history - and `"a3f1..."` you can read and copy beats `BinData(4,...)`
      you cannot.

    The cost is 36 bytes against 16. On a cluster where one answer sheet is
    200KB, that is noise. Pydantic parses the string straight back into a
    `uuid.UUID` on read, so nothing above this layer sees a string.
    """
    if isinstance(value, dict):
        return {key: bson_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [bson_safe(item) for item in value]
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=timezone.utc)
    return value


def utc_naive(value: Any) -> Any:
    """Recursively make every naive datetime UTC. See `Doc._utc_on_naive_datetimes`."""
    if isinstance(value, dict):
        return {key: utc_naive(item) for key, item in value.items()}
    if isinstance(value, list):
        return [utc_naive(item) for item in value]
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def as_date(value: Any) -> Any:
    """Narrow a stored datetime back to the `date` the field declares."""
    return value.date() if isinstance(value, datetime) else value


def unique_by(items: list, attribute: str, label: str) -> list:
    """Refuse a duplicate inside an embedded array.

    Each of these was a UNIQUE constraint while the array was a table:
    `uq_answer_keys_assessment_item`, `uq_responses_submission_item` and
    `uq_least_mastered_report_position`. No index can reach inside an array to
    replace them, so the rule lives on the document - and it is not cosmetic. A
    second response for item 7 would be counted twice in the score, and a
    duplicated answer key would make the right answer depend on which copy was
    read first.
    """
    seen = [getattr(item, attribute) for item in items]
    duplicates = {value for value in seen if seen.count(value) > 1}
    if duplicates:
        listed = ", ".join(str(value) for value in sorted(duplicates))
        raise ValueError(f"Duplicate {label}: {listed}.")
    return items


class EmbeddedDoc(BaseModel):
    """A sub-document: stored inside its parent, never on its own.

    Shares the parent's tolerance for fields it no longer declares, and its
    insistence that every datetime read back is UTC.
    """

    model_config = ConfigDict(extra="ignore")

    @model_validator(mode="before")
    @classmethod
    def _utc_on_naive_datetimes(cls, data: Any) -> Any:
        return utc_naive(data) if isinstance(data, dict) else data
