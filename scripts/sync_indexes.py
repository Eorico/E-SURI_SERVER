"""Apply the index definitions in `api/shared/infrastructure/indexes.py` to the cluster.

    python scripts/sync_indexes.py

This replaces `scripts/migrate.py`, and it is a different kind of thing. SQL
migrations were append-only history: once a statement had run somewhere, editing
it meant two databases that claimed the same version while holding different
schemas, so the file could never be touched again. Creating an index is
idempotent, so this declares the state the cluster should be in and converges on
it. Run it as often as you like, including on every deploy.

It will refuse rather than guess. An index that already exists under the same
name but with different keys is a disagreement between the code and the cluster,
and MongoDB raises on it - which is the useful outcome, because quietly keeping
the old definition would leave a query plan nobody could explain.
"""

from __future__ import annotations

# Run as `python scripts/<name>.py` from the backend folder: Python puts this
# file's own directory on sys.path, not the project root, so `api` would not be
# importable without this.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pymongo.errors import OperationFailure, PyMongoError

from api.shared.infrastructure.config import settings
from api.shared.infrastructure.indexes import SCHEMA, ensure_indexes
from api.shared.infrastructure.mongo import get_database, ping


def report_obsolete(db) -> None:
    """Name indexes the cluster holds that the schema no longer declares.

    `ensure_indexes` only ever creates, so renaming one - `uq_users_username`
    to `uq_users_username_key`, say - leaves the old one behind, still enforced
    and no longer described anywhere in the code. They are reported rather than
    dropped: an index nobody declared might be one somebody added on purpose to
    rescue a slow query, and dropping that from a script run during a deploy is
    not a surprise worth risking.
    """
    declared = {spec.collection: {ix.document["name"] for ix in spec.indexes} for spec in SCHEMA}
    stale: list[tuple[str, str]] = []

    for collection, names in declared.items():
        if collection not in db.list_collection_names():
            continue
        for found in db[collection].index_information():
            if found != "_id_" and found not in names:
                stale.append((collection, found))

    if not stale:
        return

    print(f"\n{len(stale)} index(es) present but no longer declared:")
    for collection, name in stale:
        print(f"  {collection:<22} {name}")
    print("\nIf it was renamed or removed, drop it:")
    for collection, name in stale:
        print(f"  db.{collection}.dropIndex({name!r})")


def main() -> int:
    target = settings.MONGODB_URI
    # Never print a URI: an Atlas SRV string carries the password.
    host = target.split("@")[-1].split("/")[0] if "@" in target else target
    print(f"cluster  : {host}")
    print(f"database : {settings.MONGODB_DB}")

    try:
        print(f"reachable: yes ({ping()} ms)")
    except Exception as exc:
        print(f"reachable: NO - {exc}")
        print(
            "\nCheck MONGODB_URI in backend/.env, and that this machine's IP is on\n"
            "the cluster's access list (Atlas: Network Access)."
        )
        return 1

    db = get_database()
    expected = sum(len(spec.indexes) for spec in SCHEMA)
    print(f"\napplying {expected} indexes across {len(SCHEMA)} collections...")

    try:
        created = ensure_indexes(db)
    except OperationFailure as exc:
        print(f"\nREFUSED: {exc}")
        print(
            "\nAn index of that name already exists with different keys. Drop it and\n"
            "run this again:  db.<collection>.dropIndex('<name>')"
        )
        return 1
    except PyMongoError as exc:
        print(f"\nFAILED: {exc}")
        return 1

    for collection, names in sorted(created.items()):
        print(f"  {collection:<22} {len(names):>2}  {', '.join(sorted(names))}")

    print(f"\nok - {sum(len(n) for n in created.values())} indexes in place")
    report_obsolete(db)
    print("Next:  python scripts/seed.py        (the school, subjects and sections)")
    print("       python scripts/bootstrap_admin.py   (the first administrator)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
