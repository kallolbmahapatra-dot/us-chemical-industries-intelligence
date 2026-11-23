"""M §3 ``contracts-pure``: ``cii.contracts`` imports only pydantic, the stdlib and itself."""

from __future__ import annotations

import ast
from pathlib import Path

import cii.contracts

CONTRACTS_DIR = Path(cii.contracts.__file__).parent
ALLOWED_THIRD_PARTY = {"pydantic"}


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules.add(node.module)
    return modules


def test_contracts_import_no_other_cii_package_or_framework() -> None:
    import sys

    for path in sorted(CONTRACTS_DIR.glob("*.py")):
        for module in _imported_modules(path):
            top = module.split(".")[0]
            if top == "cii":
                assert module.startswith("cii.contracts"), f"{path.name} imports {module}"
            else:
                assert top in sys.stdlib_module_names or top in ALLOWED_THIRD_PARTY or (
                    top == "__future__"
                ), f"{path.name} imports {module}"
