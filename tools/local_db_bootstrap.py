"""Prepare the *local* compose PostgreSQL: roles, the ``cii`` database and every migration.

Usage (inside the compose ``migrate`` service; see docs/runbooks/LOCAL_DEVELOPMENT.md)::

    python tools/local_db_bootstrap.py

This is a local-development convenience, not the operator migration path. It refuses to run unless

* ``CII_ENVIRONMENT`` is ``local``, and
* the admin URL (``CII_LOCAL_DB_ADMIN_URL``) points at the compose host ``postgres`` or a loopback
  address — never a remote or Supabase database.

Migrations against any shared or production database stay an owner-authorized operator action
(``alembic upgrade head`` with ``CII_MIGRATION_CONFIRM_DATABASE``; ADR-0017). Connections use the
same ``sslmode=verify-full`` TLS as the application, against the local CA that
``docker/make-local-certs.sh`` generated. Roles mirror the ones the migrations grant to
(``cii_migrator``, ``cii_worker``, ``cii_app``, ``cii_eval``); the local server uses trust
authentication inside the compose network, so no password exists to leak.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cii.platform.migrations import current_revision, head_revision, upgrade

ROLES = ("cii_migrator", "cii_worker", "cii_app", "cii_eval")
LOCAL_HOSTS = frozenset({"postgres", "localhost", "127.0.0.1"})
DATABASE = "cii"


def _admin_url() -> URL:
    raw = os.environ.get("CII_LOCAL_DB_ADMIN_URL", "postgresql://postgres@postgres:5432/postgres")
    url = make_url(raw)
    if os.environ.get("CII_ENVIRONMENT", "").strip().lower() != "local":
        raise SystemExit("refusing: CII_ENVIRONMENT must be 'local' for the local bootstrap")
    if url.host not in LOCAL_HOSTS:
        raise SystemExit("refusing: the local bootstrap only targets the compose or loopback database")
    return url.set(drivername="postgresql+psycopg")


def _connect_args() -> dict[str, str]:
    root = os.environ.get("CII_DATABASE_SSL_ROOT_CERT", "/certs/ca.crt")
    return {"sslmode": "verify-full", "sslrootcert": root, "connect_timeout": "10"}


def main() -> int:
    admin = _admin_url()
    engine = create_engine(admin, connect_args=_connect_args(), isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as connection:
            for role in ROLES:
                if connection.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role}).first() is None:
                    connection.execute(text(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB NOBYPASSRLS"))
            if connection.execute(text("SELECT 1 FROM pg_database WHERE datname = :d"), {"d": DATABASE}).first() is None:
                connection.execute(text(f"CREATE DATABASE {DATABASE}"))
            connection.execute(text(f"GRANT CREATE ON DATABASE {DATABASE} TO cii_migrator"))
            connection.execute(text(f"REVOKE ALL ON DATABASE {DATABASE} FROM PUBLIC"))
            connection.execute(text(f"GRANT CONNECT ON DATABASE {DATABASE} TO {', '.join(ROLES)}"))
    finally:
        engine.dispose()
    target = create_engine(admin.set(database=DATABASE), connect_args=_connect_args())
    try:
        with target.begin() as connection:
            connection.execute(text("SET ROLE cii_migrator"))
            before = current_revision(connection)
            upgrade(connection)
            after = current_revision(connection)
    finally:
        target.dispose()
    print(f"local database '{DATABASE}': revision {before or 'none'} -> {after} (head {head_revision()})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
