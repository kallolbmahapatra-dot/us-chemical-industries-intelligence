"""Test-wide safeguards.

N §1: no live SEC, IIT, Qdrant or database calls in unit tests. Every test runs with Python-level
socket connections, DNS resolution and psycopg (libpq) connections blocked, so an accidental
network call fails loudly instead of reaching a real service.
"""

from __future__ import annotations

import socket
import ssl
from collections.abc import Iterator
from typing import Any, NoReturn

import psycopg
import pytest


class NetworkAccessBlocked(RuntimeError):
    """Raised when a unit test attempts a real network or database connection."""


def _blocked(*_args: object, **_kwargs: object) -> NoReturn:
    raise NetworkAccessBlocked("Network access is not allowed in unit tests")


@pytest.fixture
def ca_bundle_loads(monkeypatch: pytest.MonkeyPatch) -> list[tuple[ssl.SSLContext, Any]]:
    """Record ``(context, cafile)`` for every CA load while still performing the real load.

    Proves *which* bundle was loaded into *which* context without depending on the machine's
    trust store (a bundle whose certificates the system already trusts adds nothing countable).
    """
    calls: list[tuple[ssl.SSLContext, Any]] = []
    original = ssl.SSLContext.load_verify_locations

    def spy(self: ssl.SSLContext, cafile: Any = None, capath: Any = None, cadata: Any = None):
        calls.append((self, cafile))
        return original(self, cafile, capath, cadata)

    monkeypatch.setattr(ssl.SSLContext, "load_verify_locations", spy)
    return calls


@pytest.fixture(autouse=True)
def _outbound_sec_links_reset() -> Iterator[None]:
    """The UI's outbound-link switch is process-wide; a demo-mode page test must not leak it."""
    from app.components.sec_links import set_outbound_links_enabled

    set_outbound_links_enabled(True)
    yield
    set_outbound_links_enabled(True)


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
