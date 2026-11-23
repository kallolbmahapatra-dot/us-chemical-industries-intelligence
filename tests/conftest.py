"""Test-wide safeguards.

N §1: no live SEC, IIT, Qdrant or database calls in unit tests. Every test runs with Python-level
socket connections, DNS resolution and psycopg (libpq) connections blocked, so an accidental
network call fails loudly instead of reaching a real service.
"""

from __future__ import annotations

import socket
from typing import NoReturn

import psycopg
import pytest


class NetworkAccessBlocked(RuntimeError):
    """Raised when a unit test attempts a real network or database connection."""


def _blocked(*_args: object, **_kwargs: object) -> NoReturn:
    raise NetworkAccessBlocked("Network access is not allowed in unit tests")


@pytest.fixture(autouse=True)
def _block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket.socket, "connect", _blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)
    monkeypatch.setattr(socket, "getaddrinfo", _blocked)
    monkeypatch.setattr(socket, "gethostbyname", _blocked)
    monkeypatch.setattr(socket, "gethostbyname_ex", _blocked)
    monkeypatch.setattr(psycopg, "connect", _blocked)
    monkeypatch.setattr(psycopg.Connection, "connect", classmethod(_blocked))
    monkeypatch.setattr(psycopg.AsyncConnection, "connect", classmethod(_blocked))
