"""The shared contract package stays neutral ground between the UI and the backend (ADR-0018).

``api_contract`` holds the wire models and the route table of the canonical public API v1. The Streamlit UI
(``app``) and the backend's public router (``cii.api.public_v1``) both import it, so a change to a model changes
the client, the server and the generated OpenAPI document together. These rules keep it that way:

* the package imports only the standard library and pydantic: never ``app``, never ``cii``, no network library;
* inside ``cii`` only the HTTP layer (``cii.api``) imports it: domain modules never depend on the wire format;
* the backend router serves exactly the route table (checked in ``tests/unit/api/test_public_v1_contract.py``).
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

from tests.ui_support import REPO_ROOT

CONTRACT = REPO_ROOT / "api_contract"
BACKEND = REPO_ROOT / "cii"
ALLOWED_THIRD_PARTY = {"pydantic"}


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module)
    return found


def test_contract_package_imports_only_stdlib_and_pydantic() -> None:
    offenders: list[tuple[str, str]] = []
    for path in sorted(CONTRACT.rglob("*.py")):
        for module in _imports(path):
            top = module.split(".")[0]
            if top == "api_contract" or top in sys.stdlib_module_names or top in ALLOWED_THIRD_PARTY:
                continue
            offenders.append((str(path.relative_to(REPO_ROOT)), module))
    assert not offenders, offenders


def test_only_the_backend_http_layer_imports_the_wire_contract() -> None:
    offenders: list[str] = []
    for path in sorted(BACKEND.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        relative = path.relative_to(BACKEND)
        if relative.parts[0] == "api":
            continue
        if any(m == "api_contract" or m.startswith("api_contract.") for m in _imports(path)):
            offenders.append(str(relative))
    assert not offenders, offenders


def test_backend_router_exists_and_uses_the_contract() -> None:
    router = BACKEND / "api" / "public_v1"
    imports = set().union(*(_imports(p) for p in router.rglob("*.py")))
    assert "api_contract.routes" in imports and any(m.startswith("api_contract.models") for m in imports)
