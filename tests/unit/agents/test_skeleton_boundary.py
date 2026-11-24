"""The agent skeleton cannot reach a provider, and stays a skeleton until the M6/M7 exits (O §2).

O §2 allows only "state model, graph wiring with stub nodes, JSON extraction utilities, unit
tests" before the baseline gate, and forbids "integrating real tools and prompts into the graph"
before the M6 and M7 exits. These tests make that boundary mechanical:

* statically, ``cii.agents`` imports only the standard library, pydantic, ``cii.contracts`` and
  itself, so no model gateway, vector store, database, SEC client or HTTP library is reachable;
* at runtime, importing every skeleton module in a fresh, isolated interpreter loads no HTTP,
  TLS, SDK or database module and no ``cii.platform`` adapter;
* the package contains only the skeleton modules; adding ``nodes/``, ``tools/``, ``prompts.py`` or
  ``planner_templates.py`` (M §1) fails here and must be an explicit, reviewed change after the gate.

The autouse guard in ``tests/conftest.py`` additionally blocks sockets, DNS and libpq in every test.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import cii.agents

AGENTS_DIR = Path(cii.agents.__file__).parent
SKELETON_MODULES = {"__init__", "graph", "json_extract", "state"}
ALLOWED_THIRD_PARTY = {"pydantic"}
# ``socket`` is not listed: pydantic loads it (via ``email.utils``) as soon as any model class is
# defined, so its presence says nothing about network use. Connections are blocked by conftest.
FORBIDDEN_AT_RUNTIME_TOP = {"httpx", "httpcore", "openai", "psycopg", "sqlalchemy", "ssl",
                            "urllib3", "requests", "langgraph", "langchain", "qdrant_client"}
FORBIDDEN_AT_RUNTIME_EXACT = {"urllib.request", "http.client"}
FORBIDDEN_CII_PREFIXES = ("cii.platform", "cii.config", "cii.preflight", "cii.live_checks")


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                found.add("cii.agents" if node.level == 1 else "cii")
            elif node.module:
                found.add(node.module)
    return found


def test_the_package_contains_only_the_skeleton_modules() -> None:
    entries = {p.stem for p in AGENTS_DIR.iterdir() if p.name != "__pycache__"}
    assert entries == SKELETON_MODULES, (
        "cii.agents may hold only the pre-gate skeleton (O §2); nodes, tools, prompts and planner "
        "templates are added after the M6 and M7 exits"
    )


def test_skeleton_imports_only_stdlib_pydantic_and_contracts() -> None:
    for path in sorted(AGENTS_DIR.glob("*.py")):
        for module in _imports(path):
            top = module.split(".")[0]
            if top == "cii":
                assert module.startswith(("cii.contracts", "cii.agents")), f"{path.name}: {module}"
            else:
                assert top in sys.stdlib_module_names or top in ALLOWED_THIRD_PARTY or (
                    top == "__future__"
                ), f"{path.name} imports {module}"


def test_importing_the_skeleton_loads_no_provider_transport_or_adapter() -> None:
    checkout = AGENTS_DIR.parent.parent  # import the code under test, not an installed copy
    program = (
        "import json, sys\n"
        f"sys.path.insert(0, {str(checkout)!r})\n"
        "import cii.agents, cii.agents.graph, cii.agents.json_extract, cii.agents.state\n"
        "assert cii.agents.__file__.startswith(sys.path[0]), cii.agents.__file__\n"
        "print(json.dumps(sorted(sys.modules)))\n"
    )
    loaded = json.loads(
        subprocess.run(
            [sys.executable, "-I", "-c", program], check=True, capture_output=True, text=True,
            cwd=checkout,
        ).stdout
    )
    forbidden = [
        name for name in loaded
        if name.split(".")[0] in FORBIDDEN_AT_RUNTIME_TOP
        or name in FORBIDDEN_AT_RUNTIME_EXACT
        or name.startswith(FORBIDDEN_CII_PREFIXES)
    ]
    assert forbidden == []
    assert {"cii.agents.graph", "cii.agents.json_extract", "cii.agents.state"} <= set(loaded)


def test_the_full_skeleton_path_runs_offline_and_deterministically() -> None:
    from cii.agents.graph import ENTRY, Condition, next_step
    from cii.agents.json_extract import extract_json_object
    from cii.agents.state import Plan

    text = json.dumps({
        "plan_version": "plan.v1", "intent": "catalogue_question", "target_ciks": [],
        "time_scope": {"kind": "any"}, "answer_style": "catalogue",
        "steps": [{"step_id": "s1", "tool": "catalogue_lookup",
                   "args": {"issuer_ciks": [], "include_availability": True}, "purpose": "list"}],
    })
    first = Plan.model_validate(extract_json_object(text))
    assert Plan.model_validate(extract_json_object(text)) == first
    node = ENTRY
    for condition in (Condition.ok, Condition.allow, Condition.plan_valid):
        node = next_step(node, condition).target
    assert node.value == "executor"  # the next node would run tools: not implemented before the gate
