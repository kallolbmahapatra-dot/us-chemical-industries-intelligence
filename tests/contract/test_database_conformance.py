"""Database port conformance: the SQLAlchemy adapter (stub engine) and the fake behave alike."""

from __future__ import annotations

from collections.abc import Callable

import psycopg.errors
import pytest
from sqlalchemy.exc import OperationalError

from cii.contracts.enums import ErrorCode
from cii.contracts.errors import StorageError
from cii.platform.db import Database, DatabaseHealth
from tests.fakes.database import FakeDatabase
from tests.fakes.sqlalchemy_stub import StubEngine, stub_database

AUTH_FAILURE = StorageError(
    ErrorCode.STORE_READ_FAILED,
    retryable=False,
    user_message="The database rejected the configured credentials.",
    details={"component": "postgres", "failure": "authentication", "sqlstate": "28P01"},
)

IMPLEMENTATIONS: list[tuple[str, Callable[[], Database], Callable[[], Database]]] = [
    (
        "sqlalchemy",
        lambda: stub_database(StubEngine()),
        lambda: stub_database(StubEngine(fail_with=OperationalError(
            "SELECT 1", {}, psycopg.errors.InvalidPassword("x")))),
    ),
    ("fake", FakeDatabase, lambda: FakeDatabase(error=AUTH_FAILURE)),
]


@pytest.fixture(params=IMPLEMENTATIONS, ids=[impl[0] for impl in IMPLEMENTATIONS])
def implementation(request: pytest.FixtureRequest):
    return request.param


def test_health_check_returns_database_health(implementation) -> None:
    _, healthy, _ = implementation
    database = healthy()
    assert isinstance(database, Database)
    health = database.health_check()
    assert isinstance(health, DatabaseHealth)
    assert health.ok and health.version_supported
    database.dispose()


def test_failures_surface_as_storage_errors(implementation) -> None:
    _, _, failing = implementation
    with pytest.raises(StorageError) as caught:
        failing().health_check()
    assert caught.value.code is ErrorCode.STORE_READ_FAILED
    assert caught.value.details["failure"] == "authentication"
    assert caught.value.retryable is False
