"""Stub SQLAlchemy engine/connection for exercising ``SqlAlchemyDatabase`` without a driver."""

from __future__ import annotations

from typing import Any, Self

from cii.platform.db import DatabaseConfig, SqlAlchemyDatabase
from tests.helpers import DB_TEST_PASSWORD

DIRECT_URL = f"postgresql://cii_app:{DB_TEST_PASSWORD}@db.abcdefghijkl.supabase.co:5432/postgres"


class StubResult:
    def __init__(self, row: Any = None, scalar: Any = None) -> None:
        self._row, self._scalar = row, scalar

    def one(self) -> Any:
        return self._row

    def scalar(self) -> Any:
        return self._scalar


class StubConnection:
    def __init__(self, engine: StubEngine) -> None:
        self.engine = engine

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
        if "pg_stat_ssl" in sql:
            return StubResult(scalar=self.engine.tls)
        return StubResult()

    def rollback(self) -> None:
        self.engine.rollbacks += 1


class StubEngine:
    def __init__(self, *, row: Any = (160004, "16.4", "30s", "on"), tls: Any = True,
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
