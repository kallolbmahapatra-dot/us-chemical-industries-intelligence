"""Export of the versioned OpenAPI contract of the HTTP API (``schemas/openapi.v1.json``).

``python -m cii.api.openapi`` (from the repository root) writes the document; ``--check`` compares
a fresh export with the committed file and writes nothing. ``tests/unit/api/test_openapi_contract.py``
runs the same comparison, so a route or schema change cannot land without a reviewed diff of the
contract the UI integrates against. Generation builds no service and contacts no provider.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from cii.api.app import openapi_document

DEFAULT_PATH = Path("schemas") / "openapi.v1.json"


def render() -> str:
    return json.dumps(openapi_document(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export the CII HTTP API OpenAPI document.")
    parser.add_argument("--check", action="store_true", help="compare with the committed file")
    parser.add_argument("--path", type=Path, default=DEFAULT_PATH)
    args = parser.parse_args(argv)
    path: Path = args.path
    rendered = render()
    if args.check:
        current = path.read_text(encoding="utf-8") if path.exists() else ""
        if current != rendered:
            sys.stderr.write(f"{path} differs from the API\n")
            return 1
        sys.stdout.write(f"{path} matches the API\n")
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(rendered, encoding="utf-8")
    sys.stdout.write(f"wrote {path}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
