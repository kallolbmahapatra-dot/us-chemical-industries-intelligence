#!/usr/bin/env python3
"""Extract the normative SQL of E_DATA_MODEL.md into one file per migration (package 0.9.3).

E_DATA_MODEL.md §3 is the single normative source. `sql/` holds generated copies so reviewers and tests can run
them; `validate_package.py` fails if a generated file differs from a fresh extraction.

    python tools/extract_sql.py            # rewrite sql/ from E_DATA_MODEL.md
    python tools/extract_sql.py --check    # exit 1 if sql/ is stale
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEADING = re.compile(r"^### 3\.(\d+) Migration `(\d{4}_[a-z_]+)`\s*$", re.M)
BLOCK = re.compile(r"```sql\n(.*?)```", re.S)


def migrations(text: str) -> dict[str, str]:
    """Return {file name: sql} in migration order; a block starting with '-- DOWNGRADE' becomes <name>.down.sql."""
    heads = list(HEADING.finditer(text))
    out: dict[str, str] = {}
    for i, h in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else text.index("\n## 4.", h.end())
        section, name = h.group(1), h.group(2)
        up, down = [], []
        for b in BLOCK.findall(text[h.end():end]):
            (down if b.lstrip().startswith("-- DOWNGRADE") else up).append(b)
        banner = f"-- GENERATED from E_DATA_MODEL.md §3.{section} by tools/extract_sql.py — do not edit; edit E instead.\n"
        if up:
            out[f"{name}.sql"] = banner + "\n".join(up)
        if down:
            out[f"{name}.down.sql"] = banner + "\n".join(down)
    return out


def main(argv: list[str]) -> int:
    text = (ROOT / "E_DATA_MODEL.md").read_text(encoding="utf-8")
    files = migrations(text)
    target = ROOT / "sql"
    if "--check" in argv:
        stale = [n for n, s in files.items() if not (target / n).exists() or (target / n).read_text(encoding="utf-8") != s]
        extra = sorted(p.name for p in target.glob("*.sql") if p.name not in files)
        for n in stale + extra:
            print(f"STALE sql/{n}")
        return 1 if stale or extra else 0
    target.mkdir(exist_ok=True)
    for old in target.glob("*.sql"):
        old.unlink()
    for name, sql in files.items():
        (target / name).write_text(sql, encoding="utf-8", newline="\n")
    print(f"wrote {len(files)} files to sql/")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
