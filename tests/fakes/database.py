"""``FakeDatabase``: scripted ``Database`` port implementation (no driver, no SQL)."""

from __future__ import annotations

from cii.contracts.errors import CIIError
from cii.platform.db import DatabaseHealth

HEALTHY = DatabaseHealth(
    server_version_num=160004,
    server_version="16.4",
    statement_timeout_ms=30000,
    statement_timeout_applied=True,
    read_only_transaction=True,
    tls_in_use=True,
    latency_ms=1,
)


class FakeDatabase:
    def __init__(self, health: DatabaseHealth = HEALTHY, *, error: CIIError | None = None) -> None:
        self._health = health
        self._error = error
        self.health_checks = 0
        self.disposed = False

    def health_check(self) -> DatabaseHealth:
        self.health_checks += 1
        if self._error is not None:
            raise self._error
        return self._health

    def dispose(self) -> None:
        self.disposed = True
