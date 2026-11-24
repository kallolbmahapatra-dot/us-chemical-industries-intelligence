"""Shared fixtures for CII application tests."""

from __future__ import annotations

import socket
from datetime import UTC, datetime
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
ARCH = REPO_ROOT / "architecture-design" / "v0.9.3"
FIXED_NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)


@pytest.fixture
def fixed_clock():
    return lambda: FIXED_NOW


@pytest.fixture
def bundle(fixed_clock):
    from cii.app_services.bundle import build_services
    from cii.contracts.app_views import ServiceMode

    return build_services(ServiceMode.DEMO, clock=fixed_clock)


@pytest.fixture
def no_network(monkeypatch):
    """Fail loudly if anything opens an outbound network connection (provider, SEC, DB, Qdrant…)."""
    attempts: list[object] = []

    def guarded_connect(self, address, *args, **kwargs):  # type: ignore[no-untyped-def]
        attempts.append(address)
        raise AssertionError(f"Unexpected network connection to {address!r}")

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect)
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: guarded_connect(None, a[0] if a else None))
    return attempts
