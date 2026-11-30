"""Store every account's role in full: `administrator/assessment-coordinator`.

Accounts written before this change say only `administrator` and keep the kind
of administrator in a second field. They still read correctly - the model
understands both forms - but the database is easier to read and query when it
says what someone is in one place. This rewrites them.

Safe to run more than once; an account already in the new form is skipped.

    python scripts/migrate_role_names.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from api.core.mongo import get_database, ping  # noqa: E402
from api.repositories.profile_repository import ProfileRepository  # noqa: E402


def main() -> int:
    ping()
    db = get_database()
    changed = ProfileRepository(db).rewrite_stored_roles()
    print(f"{changed} account(s) rewritten.")
    for document in db["users"].find({}, {"username": 1, "role": 1}).sort("username", 1):
        print(f"  {str(document.get('username')):<18} {document['role']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
