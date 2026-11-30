"""JSON Schema export of the contracts (F §7; N §3 test CT-01).

``python -m cii.contracts.export`` (run from the repository root) writes ``schemas/contracts.json``;
``--check`` compares a fresh export with the committed file and writes nothing. The snapshot test in
``tests/unit/contracts/test_schema_snapshot.py`` runs the same comparison on every test run, so a
contract change cannot land without its snapshot, and a reviewer sees the change as a diff.

Every pydantic model and enumeration defined in a ``cii.contracts`` module is exported; nothing
has to be registered. F §7 versioning rule: an additive optional field is a minor bump, anything
else a major bump with an ADR amendment. This module cannot decide which of those a diff is; the
snapshot diff is what the reviewer applies the rule to.
"""

from __future__ import annotations

import argparse
import enum
import importlib
import inspect
import json
import pkgutil
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel

import cii.contracts
from cii.contracts import CONTRACT_VERSION

# Relative to the working directory (run it from the repository root), never to the installed
# package: an installed wheel must not write into site-packages.
DEFAULT_SNAPSHOT = Path("schemas") / "contracts.json"


def contract_schemas() -> dict[str, Any]:
    models: dict[str, Any] = {}
    enums: dict[str, Any] = {}
    for info in pkgutil.iter_modules(cii.contracts.__path__):
        if info.name == "export":
            continue
        module = importlib.import_module(f"cii.contracts.{info.name}")
        for name, obj in vars(module).items():
            if not inspect.isclass(obj) or obj.__module__ != module.__name__:
                continue
            if issubclass(obj, BaseModel):
                models[f"{info.name}.{name}"] = obj.model_json_schema()
            elif issubclass(obj, enum.Enum):
                enums[f"{info.name}.{name}"] = [member.value for member in obj]
    return {
        "contract_version": CONTRACT_VERSION,
        "models": dict(sorted(models.items())),
        "enums": dict(sorted(enums.items())),
    }


def render() -> str:
    return json.dumps(contract_schemas(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export the contract JSON Schemas.")
    parser.add_argument("--check", action="store_true", help="compare with the snapshot only")
    parser.add_argument("--path", type=Path, default=DEFAULT_SNAPSHOT, help="snapshot file")
    args = parser.parse_args(argv)
    path: Path = args.path
    rendered = render()
    if args.check:
        current = path.read_text(encoding="utf-8") if path.exists() else ""
        if current != rendered:
            sys.stderr.write(f"{path} differs from the contracts\n")
            return 1
        sys.stdout.write(f"{path} matches the contracts\n")
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(rendered, encoding="utf-8")
    sys.stdout.write(f"wrote {path}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
