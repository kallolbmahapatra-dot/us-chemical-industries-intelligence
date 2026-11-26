"""EV-I-02 on the implementation's migration chain (N §3 evaluation row; E §3.14; L §3.4).

The sealed adversarial suite ``architecture-design/v0.9.3/tests/db/test_evaluation_freeze_db.py``
was executed for package 0.9.3 against the package's own ``sql/0001 … 0014``. The implementation
applies those 14 files verbatim **plus** the additive migrations 0015-0017, any of which could
weaken the evaluation guards (for example through a grant). This test runs the sealed suite,
unchanged, against every ``db/migrations/sql/*.sql`` up-migration of this repository, so a pass
shows that the database-enforced held-out lock and freeze survive the full chain.

The sealed package is never modified: the suite and the implementation SQL are copied into a
temporary directory laid out like the package (``tests/db`` + ``sql``). Like the rest of
``tests/integration`` it needs a disposable loopback PostgreSQL (``CII_TEST_DATABASE_URL``,
trust authentication for the four CII roles, as in CI) and the ``psql`` client.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.integration import pg

ROOT = Path(__file__).resolve().parents[2]
SEALED_DB_TESTS = ROOT / "architecture-design" / "v0.9.3" / "tests" / "db"
MIGRATIONS = ROOT / "db" / "migrations" / "sql"

pytestmark = pytest.mark.skipif(
    not pg.available() or shutil.which("psql") is None,
    reason="CII_TEST_DATABASE_URL is not set or psql is missing (see tests/integration/pg.py)",
)


def test_the_sealed_ev_i_02_matrix_passes_on_the_full_implementation_chain(
    tmp_path: Path,
) -> None:
    url = pg.configured_url()
    assert url is not None
    package = tmp_path / "package"
    shutil.copytree(SEALED_DB_TESTS, package / "tests" / "db")
    (package / "sql").mkdir()
    ups = sorted(p for p in MIGRATIONS.glob("*.sql") if not p.name.endswith(".down.sql"))
    assert ups[-1].name.startswith("0017_"), "update this test when a migration is added"
    for path in MIGRATIONS.glob("*.sql"):
        shutil.copy2(path, package / "sql" / path.name)
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    env = {
        **os.environ,
        "CII_TEST_PG": f"host={url.host} port={url.port or 5432}",
        "CII_TEST_PG_SUPER": url.username or "postgres",
        "CII_EVIDENCE_DIR": str(evidence),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            "tests/db/test_evaluation_freeze_db.py",
        ],
        cwd=package,
        env=env,
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout[-6000:] + completed.stderr[-2000:]
    matrix = json.loads((evidence / "c08_db_attempt_matrix.json").read_text(encoding="utf-8"))
    assert len(matrix) >= 150
    mismatches = [row for row in matrix if row["expected"] != row["actual"]]
    assert not mismatches, mismatches[:5]
