"""Disposable-PostgreSQL harness for the integration suite.

``CII_TEST_DATABASE_URL`` names a superuser connection to a DISPOSABLE PostgreSQL (>= 15) server,
for example ``postgresql://postgres@127.0.0.1:54329/postgres``. The integration tests are skipped
when it is not set, so the default unit run needs no database. The host must be a loopback address:
these tests create and drop databases and roles and must never reach a shared or hosted server.

What the harness does (the same steps as the sealed harness ``architecture-design/v0.9.4/tests/db/
pgharness.py``, driven through the real migration runner instead of ``psql``):

1. creates the four CII roles if they are missing (login, no superuser/createrole/bypassrls);
2. creates one template database per test session and applies every migration to it as
   ``cii_migrator`` with ``cii.platform.migrations.upgrade``;
3. gives each test its own database cloned from that template, dropped afterwards.

Connections are plain local connections without TLS. That is a property of this harness only:
application code always connects with ``sslmode=verify-full`` (``cii.platform.db``).
"""

from __future__ import annotations

import os
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from sqlalchemy import URL, create_engine, text
from sqlalchemy.engine import Connection, Engine, make_url

from cii.platform.db import DatabaseConfig, SqlAlchemyDatabase
from cii.platform.migrations import upgrade

URL_VARIABLE = "CII_TEST_DATABASE_URL"
ROLES = ("cii_migrator", "cii_worker", "cii_app", "cii_eval")
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
# A syntactically valid application URL; the engine factory below ignores it and returns the
# harness engine, so no connection is ever made to this host.
_PLACEHOLDER_URL = "postgresql://cii_app:unused@db.invalid.example:5432/postgres"


def configured_url() -> URL | None:
    raw = os.environ.get(URL_VARIABLE, "").strip()
    if not raw:
        return None
    url = make_url(raw)
    if url.host not in _LOOPBACK_HOSTS:
        raise RuntimeError(f"{URL_VARIABLE} must point at a loopback PostgreSQL server")
    return url.set(drivername="postgresql+psycopg")


def available() -> bool:
    return configured_url() is not None


def _engine(url: URL, **kwargs: Any) -> Engine:
    return create_engine(url, hide_parameters=True, **kwargs)


@dataclass(frozen=True)
class PgDatabase:
    """One migrated database plus engines for the superuser and the application roles."""

    name: str
    superuser_url: URL

    def engine(self, role: str | None = None) -> Engine:
        """An engine connected as ``role`` (a CII login role) or as the superuser."""
        url = self.superuser_url.set(database=self.name)
        if role is not None:
            url = url.set(username=role, password=None)
        return _engine(url)

    def database(self, role: str) -> SqlAlchemyDatabase:
        """The production ``SqlAlchemyDatabase`` adapter running on a harness engine as ``role``."""
        engine = self.engine(role)
        return SqlAlchemyDatabase(
            DatabaseConfig(url=_PLACEHOLDER_URL), engine_factory=lambda *_a, **_k: engine
        )


@contextmanager
def _autocommit(url: URL) -> Iterator[Connection]:
    engine = _engine(url, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as connection:
            yield connection
    finally:
        engine.dispose()


def ensure_roles(admin: Connection) -> None:
    for role in ROLES:
        exists = admin.execute(
            text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": role}
        ).first()
        if exists is None:
            admin.execute(
                text(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB NOBYPASSRLS")
            )
    # Model Supabase's administrative connection role: it may inherit the CII roles.
    # This is intentionally the reverse of a CII role inheriting another CII role.
    admin.execute(
        text(
            "GRANT cii_migrator, cii_worker, cii_app, cii_eval "
            "TO CURRENT_USER WITH ADMIN OPTION"
        )
    )


def create_template(superuser_url: URL) -> str:
    """Create and migrate the session template database; return its name."""
    name = f"cii_test_template_{secrets.token_hex(4)}"
    with _autocommit(superuser_url) as admin:
        ensure_roles(admin)
        admin.execute(text(f"CREATE DATABASE {name}"))
        admin.execute(text(f"GRANT CREATE ON DATABASE {name} TO cii_migrator"))
        admin.execute(text(f"REVOKE ALL ON DATABASE {name} FROM PUBLIC"))
        admin.execute(
            text(f"GRANT CONNECT ON DATABASE {name} TO cii_migrator, cii_worker, cii_app, cii_eval")
        )
    engine = _engine(superuser_url.set(database=name))
    try:
        with engine.begin() as connection:
            connection.execute(text("SET ROLE cii_migrator"))
            upgrade(connection)
    finally:
        engine.dispose()
    return name


def clone(superuser_url: URL, template: str) -> PgDatabase:
    name = f"cii_test_{secrets.token_hex(6)}"
    with _autocommit(superuser_url) as admin:
        admin.execute(text(f"CREATE DATABASE {name} TEMPLATE {template}"))
        admin.execute(text(f"REVOKE ALL ON DATABASE {name} FROM PUBLIC"))
        admin.execute(
            text(f"GRANT CONNECT ON DATABASE {name} TO cii_migrator, cii_worker, cii_app, cii_eval")
        )
    return PgDatabase(name=name, superuser_url=superuser_url)


def empty_database(superuser_url: URL) -> PgDatabase:
    """A database with the roles but no schema (for the migration tests themselves)."""
    name = f"cii_test_empty_{secrets.token_hex(6)}"
    with _autocommit(superuser_url) as admin:
        ensure_roles(admin)
        admin.execute(text(f"CREATE DATABASE {name}"))
        admin.execute(text(f"GRANT CREATE ON DATABASE {name} TO cii_migrator"))
        admin.execute(
            text(f"GRANT CONNECT ON DATABASE {name} TO cii_migrator, cii_worker, cii_app, cii_eval")
        )
    return PgDatabase(name=name, superuser_url=superuser_url)


def drop(superuser_url: URL, name: str) -> None:
    with _autocommit(superuser_url) as admin:
        admin.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
