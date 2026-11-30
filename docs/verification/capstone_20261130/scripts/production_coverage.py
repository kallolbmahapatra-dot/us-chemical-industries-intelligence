"""Run the project's coverage report (cii.cli.coverage.build_report) against production, read-only.

Every query goes through the Supabase Management API read-only endpoint (role supabase_read_only_user,
transaction_read_only = on). The two parameters the report uses are identifiers, validated and inlined.

    python docs/verification/capstone_20261130/scripts/production_coverage.py --project-ref REF --out-dir DIR [--title T]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from cii.cli import coverage  # noqa: E402

_IDENT = re.compile(r"^[A-Za-z0-9_]{1,64}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}")


def _typed(value: Any) -> Any:
    """JSON gives dates and timestamps as text; the report expects date/datetime objects."""
    from datetime import date, datetime

    if isinstance(value, str):
        if _DATE.fullmatch(value):
            return date.fromisoformat(value)
        if _STAMP.match(value):
            return datetime.fromisoformat(value.replace(" ", "T").replace("+00", "+00:00") if value.endswith("+00") else value)
    return value


def read_only_query(ref: str):  # type: ignore[no-untyped-def]
    url = f"https://api.supabase.com/v1/projects/{ref}/database/query/read-only"

    def run(sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        for name, value in params.items():
            if not _IDENT.fullmatch(str(value)):
                raise ValueError(f"parameter {name} is not a plain identifier")
            sql = re.sub(rf":{name}\b", f"'{value}'", sql)
        body = json.dumps({"query": sql}).encode()
        req = urllib.request.Request(url, data=body, method="POST", headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=180) as response:
            rows = json.loads(response.read())
        return [{key: _typed(value) for key, value in row.items()} for row in rows]

    return run


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-ref", required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--title", default="CII corpus coverage (production)")
    args = parser.parse_args()
    report = coverage.build_report(read_only_query(args.project_ref), relationships=coverage.load_relationships())
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "coverage.json").write_text(json.dumps(report, indent=1, default=str) + "\n", encoding="utf-8")
    (args.out_dir / "coverage.md").write_text(coverage.render_markdown(report, title=args.title), encoding="utf-8")
    print(json.dumps(report["funnel"], indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
