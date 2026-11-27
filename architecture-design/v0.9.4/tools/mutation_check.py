#!/usr/bin/env python3
"""Mutation check: prove the 0.9.3 regression tests (unchanged in 0.9.4) fail when the corrected behaviour is broken again.

Copies reference/, tests/ and specs/ to a temporary directory, applies one mutation at a time, runs the relevant test file
and requires at least one failure. Exit 0 only if every mutant is killed.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

MUTANTS = [
    ("C-07 candidate order not sorted (database order kept)", "reference/cii_ref/archive_cik.py",
     "sorted(linked - {sub}, key=int)", "[c for c in linked if c != sub]", "tests/test_archive_cik.py"),
    ("C-07 lexical instead of integer ordering", "reference/cii_ref/archive_cik.py",
     "sorted(linked - {sub}, key=int)", "sorted((c.lstrip('0') for c in linked - {sub}))", "tests/test_archive_cik.py"),
    ("C-07 transient failure skips to the next candidate", "reference/cii_ref/archive_cik.py",
     '            return Resolution("retry", None, None, plan, attempts)', "            continue", "tests/test_archive_cik.py"),
    ("C-07 submitting agent accepted without being a FILER", "reference/cii_ref/archive_cik.py",
     "if p.header_accession == accession and cik in p.header_filer_ciks:", "if p.header_accession == accession:",
     "tests/test_archive_cik.py"),
    ("C-06 unbounded association (nearest marker anywhere)", "specs/availability_rules.v1.1.yaml",
     "max_marker_gap_chars: 8", "max_marker_gap_chars: 100000", "tests/test_nt_part2_parser.py"),
    ("C-06 single box treated as both representations", "reference/cii_ref/nt_part2_parser.py",
     '{"group_marked": "group_marked", "group_unmarked": "neither"}', '{"group_marked": "both_marked", "group_unmarked": "neither"}',
     "tests/test_nt_part2_parser.py"),
    ("C-06 contradictory markers ignored", "reference/cii_ref/nt_part2_parser.py",
     'st.status = "contradictory" if {"checked", "unchecked"} <= states else "ambiguous"', 'st.status = "marked"',
     "tests/test_nt_part2_parser.py"),
    ("C-06 statement (c) counted as a representation", "reference/cii_ref/nt_part2_parser.py",
     'a, b = statements["REP_EFFORT"], statements["REP_FILING_WITHIN"]',
     'a, b = statements["REP_EFFORT"], statements["STMT_ACCOUNTANT"]', "tests/test_nt_part2_parser.py"),
    ("C-05 report filing ignored (established => satisfied)", "reference/cii_ref/rule_12b25.py",
     '"filed_after_extension": "extension_not_satisfied"', '"filed_after_extension": "extension_satisfied"',
     "tests/test_rule_12b25.py"),
    ("C-05 notice existence treated as an extension", "reference/cii_ref/rule_12b25.py",
     '    if cls == "not_made":', '    return result("extension_pending", **common, representation_established=True, '
     'evidence_completeness="complete")\n    if cls == "not_made":', "tests/test_rule_12b25.py"),
    ("C-05 partial representation accepted", "specs/availability_rules.v1.1.yaml",
     "      partial: [partial]", "      partial: []", "tests/test_rule_12b25.py"),
]


def run(tmp: Path, test: str) -> int:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", test], cwd=tmp, env=env,
                          capture_output=True, text=True).returncode


def main() -> int:
    survivors = 0
    with tempfile.TemporaryDirectory() as d:
        base = Path(d) / "base"
        for sub in ("reference", "tests", "specs"):
            shutil.copytree(ROOT / sub, base / sub, ignore=shutil.ignore_patterns("__pycache__", "db"))
        rc = run(base, "tests")
        print(f"baseline (unmutated) tests: {'PASS' if rc == 0 else 'FAIL'}")
        if rc != 0:
            return 1
        for i, (label, rel, old, new, test) in enumerate(MUTANTS, 1):
            m = Path(d) / f"m{i}"
            shutil.copytree(base, m)
            f = m / rel
            text = f.read_text(encoding="utf-8")
            if text.count(old) != 1:
                print(f"M{i:02d} ERROR  mutation anchor not found exactly once: {label}")
                survivors += 1
                continue
            f.write_text(text.replace(old, new), encoding="utf-8")
            killed = run(m, test) != 0
            survivors += 0 if killed else 1
            print(f"M{i:02d} {'KILLED ' if killed else 'SURVIVED'} {label}  ({test})")
    print(f"RESULT {'PASS' if survivors == 0 else 'FAIL'}: {len(MUTANTS) - survivors}/{len(MUTANTS)} mutants killed")
    return 0 if survivors == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
