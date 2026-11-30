"""Module boundaries (M §3; F golden rule), checked on the source with ``ast``.

Three rules, the same ones ``import-linter`` and ``tools/check_public_api.py`` express in M §3:

1. **Layering.** A module imports only modules in lower layers.
2. **Public API only.** A domain module reaches another domain module only through
   ``cii.<module>.api`` (its Protocols). ``cii.contracts``, ``cii.platform``,
   ``cii.observability`` and ``cii.config`` may be imported directly: they are the shared kernel,
   the ports and adapters, the logging/tracing facade and the settings. Composition roots
   (``cii.app_services``, ``cii.cli``, ``cii.api`` and the top-level scripts) wire implementations
   and are exempt from this rule, not from layering.
3. **No SEC client above the data plane's consumers.** ``cii.agents``, ``cii.retrieval``,
   ``cii.api`` and the research facade never import ``cii.sec`` (ADR-0014; M §3).

``cii.api`` is the HTTP layer added by the backend phase; it sits above ``cii.app_services`` and
may import nothing below it except the shared kernel, platform, observability and settings.
"""

from __future__ import annotations

import ast
from pathlib import Path

import cii

PACKAGE_ROOT = Path(cii.__file__).parent

# Top to bottom. A module may import modules that appear in a LATER group only.
LAYERS: tuple[frozenset[str], ...] = (
    # Operator tooling for hosting (start-up guard, supervisor, validator). It sits on top so that
    # the validator can reuse the API's header list and the owner-run live checks; nothing imports it.
    frozenset({"deploy"}),
    frozenset({"api"}),
    frozenset({"cli", "live_checks", "preflight"}),
    frozenset({"app_services"}),
    frozenset({"evaluation"}),
    frozenset({"agents"}),
    frozenset({"retrieval", "finance", "catalogue"}),
    frozenset({"indexing", "xbrl", "guardrails"}),
    frozenset({"ingestion"}),
    frozenset({"registry", "sec"}),
    frozenset({"observability"}),
    frozenset({"platform"}),
    frozenset({"config"}),
    frozenset({"contracts"}),
)
LEVEL = {name: index for index, group in enumerate(LAYERS) for name in group}
SHARED = frozenset({"contracts", "platform", "observability", "config"})
COMPOSITION_ROOTS = frozenset(
    {"api", "deploy", "cli", "app_services", "live_checks", "preflight"}
)
# The HTTP layer talks to the facades only (plus the shared modules).
API_MAY_IMPORT = SHARED | {"app_services"}
NO_SEC_IMPORT = frozenset({"agents", "retrieval", "api"})


def _top_module(path: Path) -> str:
    relative = path.relative_to(PACKAGE_ROOT)
    first = relative.parts[0]
    return first.removesuffix(".py")


def _cii_imports(path: Path) -> list[tuple[str, int]]:
    """Absolute ``cii.*`` module names imported by ``path`` (relative imports resolved)."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    package_parts = ("cii", *path.relative_to(PACKAGE_ROOT).parts[:-1])
    found: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.extend(
                (alias.name, node.lineno) for alias in node.names if alias.name.startswith("cii.")
            )
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                module = node.module or ""
            else:
                base = package_parts[: len(package_parts) - (node.level - 1)]
                module = ".".join((*base, *(node.module.split(".") if node.module else ())))
            if module == "cii":
                # ``from cii import __version__`` reads a package attribute, not a module.
                found.extend(
                    (f"cii.{alias.name}", node.lineno)
                    for alias in node.names
                    if not alias.name.startswith("__")
                )
            elif module.startswith("cii."):
                found.append((module, node.lineno))
    return found


def _sources() -> list[Path]:
    return sorted(path for path in PACKAGE_ROOT.rglob("*.py") if "__pycache__" not in path.parts)


def test_every_top_level_module_has_a_layer() -> None:
    unknown = {_top_module(path) for path in _sources()} - set(LEVEL) - {"__init__"}
    assert not unknown, f"add these modules to LAYERS deliberately: {sorted(unknown)}"


def test_modules_import_only_lower_layers() -> None:
    violations: list[str] = []
    for path in _sources():
        source = _top_module(path)
        if source == "__init__":
            continue
        for module, line in _cii_imports(path):
            target = module.split(".")[1]
            if target == source or target not in LEVEL:
                continue
            if LEVEL[target] <= LEVEL[source]:
                violations.append(f"{path.relative_to(PACKAGE_ROOT)}:{line} imports {module}")
    assert not violations, "layering violations (M §3):\n" + "\n".join(violations)


def test_domain_modules_use_only_the_public_api_of_other_domain_modules() -> None:
    violations: list[str] = []
    for path in _sources():
        source = _top_module(path)
        if source in COMPOSITION_ROOTS or source in SHARED or source == "__init__":
            continue
        for module, line in _cii_imports(path):
            parts = module.split(".")
            target = parts[1]
            if target == source or target in SHARED or target not in LEVEL:
                continue
            if parts[2:3] != ["api"]:
                violations.append(f"{path.relative_to(PACKAGE_ROOT)}:{line} imports {module}")
    assert not violations, (
        "import another module only through cii.<module>.api (F golden rule):\n"
        + "\n".join(violations)
    )


def test_the_http_layer_reaches_the_backend_only_through_the_facades() -> None:
    violations: list[str] = []
    for path in _sources():
        if _top_module(path) != "api":
            continue
        for module, line in _cii_imports(path):
            target = module.split(".")[1]
            if target != "api" and target not in API_MAY_IMPORT:
                violations.append(f"{path.relative_to(PACKAGE_ROOT)}:{line} imports {module}")
    assert not violations, "cii.api may import only app_services and the shared modules:\n" + (
        "\n".join(violations)
    )


def test_the_sec_client_is_never_imported_by_agents_retrieval_or_the_http_layer() -> None:
    violations: list[str] = []
    for path in _sources():
        source = _top_module(path)
        relative = path.relative_to(PACKAGE_ROOT).as_posix()
        guarded = source in NO_SEC_IMPORT or relative.startswith("app_services/research")
        if not guarded:
            continue
        for module, line in _cii_imports(path):
            if module == "cii.sec" or module.startswith("cii.sec."):
                violations.append(f"{relative}:{line} imports {module}")
    assert not violations, "these modules must not import cii.sec (ADR-0014):\n" + "\n".join(
        violations
    )


def test_the_shared_kernel_imports_no_other_cii_package() -> None:
    violations = [
        f"{path.relative_to(PACKAGE_ROOT)}:{line} imports {module}"
        for path in _sources()
        if _top_module(path) == "contracts"
        for module, line in _cii_imports(path)
        if not module.startswith("cii.contracts")
    ]
    assert not violations, "\n".join(violations)
