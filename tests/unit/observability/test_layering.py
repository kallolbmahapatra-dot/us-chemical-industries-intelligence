"""M §3 layering for ``cii.observability``, checked on the source with ``ast``.

The package sits just above ``cii.platform``. In this phase it is stricter than the layer rule: it
imports ``cii.contracts`` and itself only, takes every setting as a constructor argument (no
``cii.config``), and imports nothing that could open a network connection or export a trace.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import cii.observability

PACKAGE_DIR = Path(cii.observability.__file__).parent
ALLOWED_THIRD_PARTY = {"pydantic", "yaml"}
FORBIDDEN_MODULES = {
    "socket", "ssl", "http", "http.client", "urllib.request", "urllib3", "requests", "httpx",
    "httpcore", "aiohttp", "openai", "langfuse", "opentelemetry", "smtplib", "ftplib", "asyncio",
    "subprocess",
}  # fmt: skip


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path.name}: relative imports hide the target package"
            modules.add(node.module or "")
    return modules


def _sources() -> list[Path]:
    return sorted(PACKAGE_DIR.glob("*.py"))


def test_the_expected_modules_exist() -> None:
    assert {path.name for path in _sources()} == {
        "__init__.py", "api.py", "local_adapter.py", "logging.py", "reasoning.py", "redaction.py",
        "schema.py", "tracer.py",
    }  # fmt: skip


def test_observability_imports_only_contracts_itself_and_approved_libraries() -> None:
    for path in _sources():
        for module in _imports(path):
            top = module.split(".")[0]
            if top == "cii":
                assert module.startswith(("cii.contracts", "cii.observability")), (
                    f"{path.name} imports {module}"
                )
            else:
                assert top in sys.stdlib_module_names or top in ALLOWED_THIRD_PARTY or (
                    top == "__future__"
                ), f"{path.name} imports {module}"


def test_observability_imports_nothing_that_talks_to_a_network_or_an_exporter() -> None:
    for path in _sources():
        for module in _imports(path):
            assert module not in FORBIDDEN_MODULES, f"{path.name} imports {module}"
            assert module.split(".")[0] not in FORBIDDEN_MODULES - {"http", "urllib.request"}, (
                f"{path.name} imports {module}"
            )


def test_the_stdlib_logging_module_is_not_shadowed_inside_the_package() -> None:
    import logging as stdlib_logging

    from cii.observability import logging as cii_logging

    assert stdlib_logging.__name__ == "logging" and hasattr(stdlib_logging, "getLogger")
    assert cii_logging.__name__ == "cii.observability.logging"
    assert cii_logging.logging is stdlib_logging


def test_public_names_are_importable_from_the_package() -> None:
    for name in cii.observability.__all__:
        assert hasattr(cii.observability, name), name
    assert len(set(cii.observability.__all__)) == len(cii.observability.__all__)
