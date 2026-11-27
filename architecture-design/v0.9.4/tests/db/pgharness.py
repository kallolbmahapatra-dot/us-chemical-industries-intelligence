"""Minimal psql-based harness for the C-08 database tests (no Python driver required).

Environment:
  CII_TEST_PG       libpq conninfo WITHOUT user/dbname, e.g. "host=127.0.0.1 port=55432"   (required; tests skip otherwise)
  CII_TEST_PG_SUPER superuser name (default: postgres)
The cluster must be DISPOSABLE and accept password-less local logins for the four CII test roles (e.g. initdb -A trust);
tools/run_db_tests.sh creates such a cluster. Never point these tests at a shared or production server.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROLES = ("cii_migrator", "cii_worker", "cii_app", "cii_eval")
ERR = re.compile(r"ERROR:\s+([0-9A-Z]{5}):\s*(.*)")


def available() -> bool:
    return bool(os.environ.get("CII_TEST_PG")) and shutil.which("psql") is not None


@dataclass
class Result:
    ok: bool
    sqlstate: str | None
    message: str
    stdout: str


class Pg:
    def __init__(self, db: str):
        self.base = os.environ["CII_TEST_PG"]
        self.super = os.environ.get("CII_TEST_PG_SUPER", "postgres")
        self.db = db

    def run(self, role: str | None, sql: str, *, db: str | None = None, set_role: str | None = None) -> Result:
        user = role or self.super
        script = (f"SET ROLE {set_role};\n" if set_role else "") + sql
        cmd = ["psql", "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-v", "VERBOSITY=verbose",
               f"{self.base} user={user} dbname={db or self.db}", "-f", "-"]
        p = subprocess.run(cmd, input=script, capture_output=True, text=True, timeout=120)
        m = ERR.search(p.stderr)
        return Result(p.returncode == 0, m.group(1) if m else None, (m.group(2) if m else p.stderr).strip(), p.stdout)

    def ok(self, role: str | None, sql: str, **kw) -> str:
        r = self.run(role, sql, **kw)
        assert r.ok, f"expected success for {role}: {r.sqlstate} {r.message}\n{sql}"
        return r.stdout

    def value(self, role: str | None, sql: str, **kw) -> str:
        out = self.ok(role, sql, **kw).strip()
        return out.splitlines()[-1] if out else ""


def bootstrap(pg: Pg) -> None:
    """Create roles (if missing) and a fresh database, then apply sql/0001 … 0014 as cii_migrator."""
    for r in ROLES:
        pg.ok(None, f"DO $$BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{r}') THEN "
                    f"CREATE ROLE {r} LOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB NOBYPASSRLS; END IF; END$$;", db="postgres")
    pg.ok(None, f"DROP DATABASE IF EXISTS {pg.db} WITH (FORCE);", db="postgres")
    pg.ok(None, f"CREATE DATABASE {pg.db};", db="postgres")
    # Supabase's administrative connection role is allowed to inherit the CII roles.
    # This is the inverse of an application role inheriting another CII role.
    pg.ok(None, "GRANT cii_migrator, cii_worker, cii_app, cii_eval TO CURRENT_USER;", db="postgres")
    pg.ok(None, f"GRANT CREATE ON DATABASE {pg.db} TO cii_migrator; REVOKE ALL ON DATABASE {pg.db} FROM PUBLIC; "
                f"GRANT CONNECT ON DATABASE {pg.db} TO cii_migrator, cii_worker, cii_app, cii_eval;", db="postgres")
    files = sorted(p for p in (ROOT / "sql").glob("*.sql") if not p.name.endswith(".down.sql"))
    for f in files:
        pg.ok(None, f.read_text(encoding="utf-8"), set_role="cii_migrator")


def migration(name: str) -> str:
    return (ROOT / "sql" / name).read_text(encoding="utf-8")
