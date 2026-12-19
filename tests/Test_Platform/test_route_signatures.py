"""Every route hands its path's ids to its handler.

The routes live in classes, so a method that forgets `self` loses its first
parameter: FastAPI binds the instance there and drops the name from the API,
and the handler quietly receives the routes object instead of, say, a
template id. Comparing each path's `{names}` with the handler's own path
parameters catches that on every route at once.
"""

from __future__ import annotations

import re

import pytest

from api.main import app


def _routes(routes, prefix=""):
    for route in routes:
        included = getattr(route, "original_router", None)
        if included is not None:
            yield from _routes(included.routes, prefix + route.include_context.prefix)
        elif hasattr(route, "dependant"):
            yield prefix + route.path, route


ROUTES = sorted(_routes(app.routes), key=lambda pair: pair[0])


def test_the_api_routes_are_all_found():
    # Guards the walk itself: an empty list would make the test below pass.
    assert len([path for path, _ in ROUTES if path.startswith("/api/")]) >= 60


@pytest.mark.parametrize(
    ("path", "route"), ROUTES, ids=[f"{sorted(r.methods)} {p}" for p, r in ROUTES]
)
def test_each_path_parameter_reaches_its_handler(path, route):
    in_path = set(re.findall(r"{(\w+)(?::\w+)?}", route.path_format))
    in_handler = {param.name for param in route.dependant.path_params}

    assert in_path == in_handler
