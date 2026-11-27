"""Test configuration for the CII 0.9.3 architecture-package tests.

Run from the package root (architecture-design/v0.9.3):  python -m pytest -q tests
Database tests (tests/db) need a reachable PostgreSQL >= 15 superuser DSN in CII_TEST_PG_DSN and the
`psql` client; they are skipped (and reported as skipped) otherwise.
"""

import sys
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE_ROOT / "reference"))
sys.path.insert(0, str(PACKAGE_ROOT / "tools"))
