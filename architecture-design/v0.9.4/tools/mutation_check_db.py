#!/usr/bin/env python3
"""Database mutation check for C-14: prove tests/db/test_role_membership_precondition.py fails when the 0014
role-membership precondition is broken again (package 0.9.4).

Copies tests/ and sql/ to a temporary directory, applies one mutation at a time to the generated
sql/0014_evaluation_freeze_enforcement.sql and runs the C-14 test file against the DISPOSABLE PostgreSQL named by
CII_TEST_PG (see tests/db/pgharness.py). A mutant is killed when at least one test fails. M03 is a *stricter*
predicate (a CII role may not be a member of any role) that satisfies every required case; it is expected to survive
and is reported, not counted. Exit 0 only if every other mutant is killed; exit 2 (NOT RUN) without CII_TEST_PG.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SQL = "sql/0014_evaluation_freeze_enforcement.sql"
TEST = "tests/db/test_role_membership_precondition.py"
CII = "('cii_migrator','cii_worker','cii_app','cii_eval')"
GRANTED = f"             WHERE granted_role.rolname IN {CII}\n"
MEMBER = f"               AND member_role.rolname  IN {CII}) THEN"

# (label, old, new, expected to survive)
MUTANTS = [
    ("C-14 membership check removed", "    RAISE EXCEPTION '0014: CII roles must not be members of one another';",
     "    NULL;", False),
    ("C-14 member-side condition dropped (the 0.9.3 predicate)", GRANTED + MEMBER, GRANTED.rstrip("\n") + ") THEN", False),
    ("C-14 granted-side condition dropped (stricter: a CII role may not be a member of any role)", GRANTED + MEMBER,
     f"             WHERE member_role.rolname  IN {CII}) THEN", True),
    ("role-attribute check removed",
     "    RAISE EXCEPTION '0014: application roles must not be SUPERUSER, BYPASSRLS or CREATEROLE';", "    NULL;", False),
    ("role-existence check removed",
     "    RAISE EXCEPTION '0014: roles cii_migrator, cii_worker, cii_app, cii_eval must exist (P-PG-04)';", "    NULL;", False),
    ("C-14 cii_migrator missing from the member-side list", MEMBER, MEMBER.replace("'cii_migrator',", ""), False),
]


def run(tmp: Path) -> tuple[int, str]:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", TEST], cwd=tmp, env=env,
                       capture_output=True, text=True)
    summary = [line for line in p.stdout.splitlines() if " passed" in line or " failed" in line]
    return p.returncode, (summary[-1].split(" in ")[0] if summary else "no summary")


def main() -> int:
    if not os.environ.get("CII_TEST_PG") or shutil.which("psql") is None:
        print("NOT RUN: CII_TEST_PG not set or psql missing")
        return 2
    source = (ROOT / SQL).read_text(encoding="utf-8")
    failures = 0
    with tempfile.TemporaryDirectory() as d:
        base = Path(d) / "base"
        for sub in ("tests", "sql"):
            shutil.copytree(ROOT / sub, base / sub, ignore=shutil.ignore_patterns("__pycache__"))
        rc, summary = run(base)
        print(f"baseline (unmutated): {'PASS' if rc == 0 else 'FAIL'} ({summary})")
        if rc != 0:
            return 1
        for i, (label, old, new, may_survive) in enumerate(MUTANTS, 1):
            if source.count(old) != 1:
                print(f"M{i:02d} ERROR    mutation anchor not found exactly once: {label}")
                failures += 1
                continue
            m = Path(d) / f"m{i}"
            shutil.copytree(base, m)
            (m / SQL).write_text(source.replace(old, new), encoding="utf-8")
            rc, summary = run(m)
            killed = rc != 0
            if not killed and not may_survive:
                failures += 1
            state = "KILLED  " if killed else ("SURVIVED (expected: stricter predicate)" if may_survive else "SURVIVED")
            print(f"M{i:02d} {state} {label}  ({summary})")
    counted = [m for m in MUTANTS if not m[3]]
    print(f"RESULT {'PASS' if failures == 0 else 'FAIL'}: {len(counted) - failures}/{len(counted)} required mutants killed")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
