"""Print every route the app serves: methods, path and handler name.

Run it before and after a refactor and compare the two files. If they match,
no route was lost, moved or renamed:

    python scripts/route_table.py > before.txt
    python scripts/route_table.py > after.txt
    fc before.txt after.txt        (Windows; `diff` elsewhere)

Sorted, so a router registered in a different order still compares equal.
"""

from __future__ import annotations

import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

# Run as a script, Python only looks in scripts/ for imports; the app lives
# one folder up.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from api.main import app  # noqa: E402


def endpoints(routes: Iterable[object], prefix: str = "") -> Iterator[tuple[str, str, str]]:
    """(path, methods, handler) for every route, walking into included routers.

    Newer FastAPI keeps each `include_router` as one entry that wraps the
    original router, so its routes are not in `app.routes` directly.
    """
    for route in routes:
        included = getattr(route, "original_router", None)
        if included is not None:
            context = getattr(route, "include_context", None)
            yield from endpoints(included.routes, prefix + getattr(context, "prefix", ""))
        elif hasattr(route, "methods"):
            yield (
                prefix + route.path,
                ",".join(sorted(route.methods)),
                route.endpoint.__name__,
            )


for path, methods, name in sorted(endpoints(app.routes)):
    print(f"{methods:<12} {path:<55} {name}")
