"""The shape of the code: bounded contexts, layers, and which way they depend.

These read the source rather than run it. They are what keeps the design from
eroding one convenient import at a time.

- Every context has the same four layers.
- `domain` imports no framework, no database driver and no outer layer: the
  rules of the school are plain Python.
- `application` never reaches up into `interface`.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

API = Path(__file__).resolve().parents[2] / "api"
CONTEXTS = ("identity", "school", "assessment", "scanning", "reporting", "certificates")
LAYERS = ("domain", "application", "infrastructure", "interface")

#: Libraries that belong to an adapter, never to the rules themselves.
FRAMEWORKS = {"fastapi", "starlette", "pymongo", "gridfs", "openpyxl", "cv2", "reportlab", "openai"}
#: Layers each layer must not import, in any context.
FORBIDDEN = {
    "domain": {"application", "infrastructure", "interface"},
    "application": {"interface"},
}


def _imports(path: Path) -> list[str]:
    modules = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            modules += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules.append(node.module)
    return modules


def _modules_in(layer: str) -> list[Path]:
    return sorted(p for p in API.glob(f"*/{layer}/**/*.py") if "__pycache__" not in p.parts)


@pytest.mark.parametrize("context", CONTEXTS)
def test_every_context_has_the_four_layers(context):
    for layer in LAYERS:
        assert (API / context / layer / "__init__.py").exists(), f"{context}/{layer} is missing"


@pytest.mark.parametrize("layer", sorted(FORBIDDEN))
def test_inner_layers_do_not_depend_on_outer_ones(layer):
    offences = []
    for path in _modules_in(layer):
        for module in _imports(path):
            parts = module.split(".")
            if parts[0] == "api" and len(parts) > 2 and parts[2] in FORBIDDEN[layer]:
                offences.append(f"{path.relative_to(API)} imports {module}")
    assert not offences, "\n".join(offences)


def test_the_domain_uses_no_framework_or_driver():
    offences = [
        f"{path.relative_to(API)} imports {module}"
        for path in _modules_in("domain")
        for module in _imports(path)
        if module.split(".")[0] in FRAMEWORKS
    ]
    assert not offences, "\n".join(offences)


def test_domain_errors_know_nothing_of_http():
    """The interface decides the status; an error only names what went wrong."""
    source = (API / "shared" / "domain" / "errors.py").read_text(encoding="utf-8")
    assert "status_code" not in source
    assert "fastapi" not in source
