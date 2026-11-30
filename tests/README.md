# Tests

One folder per feature, so a gap in coverage is visible from the folder list
rather than from reading every file. The suite used to be flat and named after
the mechanism each file exercised — `test_cache.py`, `test_mongo_*.py` — which
answered "what broke" but never "is this feature tested". Two features had no
coverage at all and nothing said so.

```
python -m pytest tests/                 # everything
python -m pytest tests/Test_Auth/       # one feature
python -m pytest tests/ -k scanning     # by name
```

## The folders

| Folder | What it covers |
| --- | --- |
| `Test_Auth` | Registering, the mailed confirmation code, signing in, password reset, lockout, username case, the profile photo |
| `Test_Access` | The permission table, the three administrator types, and which role reaches which endpoint |
| `Test_Terms` | Opening, closing and reopening a term; the `2026` → `2026-2027` shorthand; that a new term starts empty and the old one keeps its work |
| `Test_Classes` | Creating a class, the roster, scoping to the teacher who owns it, and the school's departments and subjects |
| `Test_Assessments` | The five types and their fixed item counts, unique test codes, and the answer key |
| `Test_Scanning` | Reading one item — single mark, blank, multiple — and the guards on the scan endpoints |
| `Test_Analysis` | Percent correct, the ranking that picks the least-mastered, the discrimination index, the statistics block, and the proficiency bands |
| `Test_Reports` | The EQWART workbook's structure and the report endpoints |
| `Test_Certificates` | Who is eligible for Completion or Participation, and who may release |
| `Test_Templates` | Uploading the DepEd workbook, the dry run, and activating it |
| `Test_Platform` | The things every feature sits on: indexes, repositories, the cache, logging, the request context and the rate limiter - plus the design itself: layer rules, change tracking and the rules each entity enforces |
| `Test_Smoke` | The whole stack over HTTP, in one request each |

## Fixtures

`conftest.py` holds everything shared. Two groups:

**Documents, against `mongomock`** — `db`, `school`, `department`,
`learning_area`, `section`, `teacher`, `klass`, `students`, `enrolled`,
`assessment`. For tests that call a layer directly.

**The app, over HTTP** — `client`, `mailbox`, `api_school`, `sign_up`,
`teacher_session`, `coordinator_session`, `open_term`, `teacher_class`. For
tests that drive real requests. `client.database` is that request's own
database, so a test can seed what the API has no endpoint to create — a
school, a section — and then do the rest over HTTP.

`sign_up(**overrides)` registers an account, reads the confirmation code out
of the captured mailbox, confirms it, and hands back a bearer token. It is
what makes a five-role access table cheap to write:

```python
head = sign_up(
    username="Head_Ramon",
    email="ramon@deped.gov.ph",
    role="administrator",
    admin_type="school_head",
)
client.get("/api/v1/classes", headers=head["headers"])
```

## What the suite runs against

`mongomock`, an in-process MongoDB. It implements most of the query language
but not the server, so it does **not** enforce unique indexes, run TTL
deletion, or carry a `partialFilterExpression` through `create_indexes`.

So the division is:

- **Here**: that the code issues the queries it means to, that documents
  round-trip, and that every route enforces the rules it claims to.
- **`scripts/doctor.py`**, against the real cluster: that the indexes exist
  and are unique, that the TTL applies, and that the connection works at all.

Anything needing a real server belongs in the second place, and the tests that
would be misleading here say so rather than pretending.
