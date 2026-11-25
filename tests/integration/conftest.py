"""Fixtures of the PostgreSQL integration suite.

The unit suite blocks every socket and every libpq connection (``tests/conftest.py``). This
directory replaces that guard with a narrower one: Python-level sockets stay blocked (no test here
may reach a provider), and libpq connections are allowed because ``tests/integration/pg.py`` has
already refused any server that is not on a loopback address.
"""

from __future__ import annotations

import socket
from collections.abc import Iterator

import pytest

from tests.conftest import _blocked
from tests.integration import pg


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if pg.available():
        return
    skip = pytest.mark.skip(reason=f"{pg.URL_VARIABLE} is not set (see tests/integration/pg.py)")
    for item in items:
        if "tests/integration/" in item.nodeid.replace("\\", "/"):
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def _block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Override of the suite-wide guard: sockets blocked, loopback libpq connections allowed."""
    monkeypatch.setattr(socket.socket, "connect", _blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)
    monkeypatch.setattr(socket, "getaddrinfo", _blocked)
    monkeypatch.setattr(socket, "gethostbyname", _blocked)
    monkeypatch.setattr(socket, "gethostbyname_ex", _blocked)


@pytest.fixture(scope="session")
def pg_template() -> Iterator[str]:
    url = pg.configured_url()
    assert url is not None
    name = pg.create_template(url)
    try:
        yield name
    finally:
        pg.drop(url, name)


@pytest.fixture
def pg_db(pg_template: str) -> Iterator[pg.PgDatabase]:
    """A freshly migrated database for one test."""
    url = pg.configured_url()
    assert url is not None
    database = pg.clone(url, pg_template)
    try:
        yield database
    finally:
        pg.drop(url, database.name)


@pytest.fixture
def pg_empty() -> Iterator[pg.PgDatabase]:
    """A database with the CII roles but no schema."""
    url = pg.configured_url()
    assert url is not None
    database = pg.empty_database(url)
    try:
        yield database
    finally:
        pg.drop(url, database.name)
