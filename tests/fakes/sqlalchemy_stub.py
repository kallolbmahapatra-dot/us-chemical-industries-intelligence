"""Stub SQLAlchemy engine/connection for exercising ``SqlAlchemyDatabase`` without a driver.

The stub models the attribute path SQLAlchemy exposes to the psycopg connection
(``Connection.connection.dbapi_connection.pgconn.ssl_in_use``) so the adapter's client-side TLS
check can be exercised. It cannot prove behaviour of a real PostgreSQL transaction; that is a
P-PG-02 preflight concern.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Self

from cii.platform.db import DatabaseConfig, SqlAlchemyDatabase
from tests.helpers import DB_TEST_PASSWORD

DIRECT_URL = f"postgresql://cii_app:{DB_TEST_PASSWORD}@db.abcdefghijkl.supabase.co:5432/postgres"
HEALTHY_ROW = (160004, "16.4", "30000", "on")


class StubResult:
    def __init__(self, row: Any = None) -> None:
        self._row = row

    def one(self) -> Any:
        return self._row


class StubConnection:
    def __init__(self, engine: StubEngine) -> None:
        self.engine = engine
        pgconn = SimpleNamespace(ssl_in_use=engine.tls)
        self.connection = SimpleNamespace(dbapi_connection=SimpleNamespace(pgconn=pgconn))

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.engine.closed += 1

    def execute(self, statement: Any) -> StubResult:
        sql = str(statement)
        self.engine.statements.append(sql)
        if self.engine.fail_with is not None:
            raise self.engine.fail_with
        if sql.startswith("SELECT current_setting"):
            return StubResult(row=self.engine.row)
        return StubResult()

    def rollback(self) -> None:
        self.engine.rollbacks += 1


class StubEngine:
    def __init__(self, *, row: Any = HEALTHY_ROW, tls: Any = True,
                 fail_with: BaseException | None = None) -> None:
        self.row, self.tls, self.fail_with = row, tls, fail_with
        self.statements: list[str] = []
        self.rollbacks = self.closed = self.disposed = 0
        self.created_with: tuple[tuple[Any, ...], dict[str, Any]] | None = None

    def connect(self) -> StubConnection:
        return StubConnection(self)

    def dispose(self) -> None:
        self.disposed += 1


def stub_database(engine: StubEngine, **config: Any) -> SqlAlchemyDatabase:
    def factory(*args: Any, **kwargs: Any) -> StubEngine:
        engine.created_with = (args, kwargs)
        return engine

    ticks = iter([1.0, 1.042])
    return SqlAlchemyDatabase(DatabaseConfig(url=DIRECT_URL, **config), engine_factory=factory,
                              clock=lambda: next(ticks))
