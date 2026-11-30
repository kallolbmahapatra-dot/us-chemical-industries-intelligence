"""System status and the visitor advisory (P-UI-05; ADR-0017 D-01).

``SystemStatusService`` answers "what is configured and reachable" for the readiness probe and
the UI. It never spends provider quota: the database health check (read-only, rolled back) is the
only live check, and its result is cached for ``cache_s`` seconds so frequent probes do not load
the database. Model, vector-store and object-store components report whether they are
configured; reachability of those providers is checked by the owner-run live checks
(``python -m cii.live_checks``), not by every probe.

Readiness levels are kept apart: *configured* (credentials present) is reported without a
``checked_at`` and the public API shows it as "unknown", never as working; *reachable/verified*
needs a check that actually ran (``checked_at`` set). The SEC worker is verified across services:
with a database, its state comes from the newest ``worker_heartbeat`` row the worker publishes
while it makes progress (``cii.platform.jobs.heartbeat_store``), not from configuration.

``VisitorAdvisory`` loads the versioned advisory document (``config/visitor_advisory.v1.yaml``).
The session service accepts only its current version.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import yaml

from cii.contracts import CONTRACT_VERSION
from cii.contracts.app_views import ComponentStatus, ServiceMode, SystemStatus
from cii.contracts.errors import CIIError
from cii.platform.clock import Clock, SystemClock
from cii.platform.db import Database
from cii.platform.jobs.heartbeat_store import LIVENESS_WINDOW, worker_liveness

ComponentName = Literal["database", "vector_store", "model_endpoint", "sec_worker", "object_store"]
ComponentState = Literal["available", "degraded", "unavailable", "not_configured"]

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
ADVISORY_PATH = REPOSITORY_ROOT / "config" / "visitor_advisory.v1.yaml"


@dataclass(frozen=True, slots=True)
class ProviderConfiguration:
    """What the composition root knows about the providers, without contacting them."""

    chat_configured: bool
    embeddings_configured: bool
    vector_store_configured: bool
    object_store_configured: bool
    object_store_writes_authorized: bool
    sec_egress_authorized: bool
    serving_index_known: bool


class SystemStatusService:
    def __init__(
        self,
        providers: ProviderConfiguration,
        *,
        mode: ServiceMode,
        database: Database | None,
        catalogue_as_of: Callable[[], datetime | None] = lambda: None,
        clock: Clock | None = None,
        cache_s: float = 30.0,
        monotonic: Callable[[], float] = time.monotonic,
        serving_index: Callable[[], bool] | None = None,
        worker_beat: Callable[[], datetime | None] | None = None,
    ) -> None:
        self._providers = providers
        self._worker_beat = worker_beat
        self._worker_cached: tuple[float, ComponentStatus] | None = None
        # Re-read on each status call (cached like the database check) instead of the one value
        # captured when the process started: an index retired later must stop reading as serving.
        self._serving_index = serving_index
        self._index_cached: tuple[float, bool] | None = None
        self._mode = mode
        self._database = database
        self._catalogue_as_of = catalogue_as_of
        self._clock = clock or SystemClock()
        self._cache_s = cache_s
        self._monotonic = monotonic
        self._lock = threading.Lock()
        self._cached: tuple[float, ComponentStatus] | None = None

    def _database_status(self) -> ComponentStatus:
        now = self._monotonic()
        with self._lock:
            if self._cached is not None and now - self._cached[0] < self._cache_s:
                return self._cached[1]
        status = self._check_database()
        with self._lock:
            self._cached = (now, status)
        return status

    def _check_database(self) -> ComponentStatus:
        checked = self._clock.now()
        if self._database is None:
            return ComponentStatus(
                component="database",
                label="Database",
                state="not_configured",
                detail="No database is configured; in-memory storage is in use.",
                checked_at=checked,
            )
        state: ComponentState
        try:
            health = self._database.health_check()
        except CIIError as exc:
            return ComponentStatus(
                component="database",
                label="Database",
                state="degraded" if exc.retryable else "unavailable",
                detail=exc.user_message,
                checked_at=checked,
            )
        state = "available" if health.ok else "degraded"
        detail = (
            "The database is reachable over verified TLS."
            if health.ok
            else "The database is reachable but a safety check failed."
        )
        return ComponentStatus(
            component="database",
            label="Database",
            state=state,
            detail=detail,
            checked_at=checked,
        )

    def _configured(
        self, component: ComponentName, label: str, configured: bool, detail: str
    ) -> ComponentStatus:
        return ComponentStatus(
            component=component,
            label=label,
            state="available" if configured else "not_configured",
            detail=detail if configured else f"{label} is not configured.",
            checked_at=None,
        )

    def _serving_index_known(self) -> bool:
        if self._serving_index is None:
            return self._providers.serving_index_known
        now = self._monotonic()
        with self._lock:
            if self._index_cached is not None and now - self._index_cached[0] < self._cache_s:
                return self._index_cached[1]
        known = bool(self._serving_index())
        with self._lock:
            self._index_cached = (now, known)
        return known

    def _sec_worker_status(self) -> ComponentStatus:
        if not self._providers.sec_egress_authorized:
            return ComponentStatus(
                component="sec_worker",
                label="SEC ingestion",
                state="not_configured",
                detail="SEC requests are disabled (no ingestion is authorized).",
                checked_at=None,
            )
        if self._worker_beat is None:
            return ComponentStatus(
                component="sec_worker",
                label="SEC ingestion",
                state="available",
                detail="SEC requests are enabled for the worker (worker liveness is not tracked).",
                checked_at=None,
            )
        now = self._monotonic()
        with self._lock:
            if self._worker_cached is not None and now - self._worker_cached[0] < self._cache_s:
                return self._worker_cached[1]
        status = self._check_worker(self._worker_beat)
        with self._lock:
            self._worker_cached = (now, status)
        return status

    def _check_worker(self, beat: Callable[[], datetime | None]) -> ComponentStatus:
        checked = self._clock.now()
        minutes = int(LIVENESS_WINDOW.total_seconds() // 60)
        try:
            liveness = worker_liveness(beat, clock=self._clock)
        except CIIError:
            return ComponentStatus(
                component="sec_worker",
                label="SEC ingestion",
                state="degraded",
                detail="The worker's heartbeat could not be read.",
                checked_at=checked,
            )
        if liveness.state == "alive":
            return ComponentStatus(
                component="sec_worker",
                label="SEC ingestion",
                state="available",
                detail=f"A worker reported progress within the last {minutes} minutes.",
                checked_at=checked,
            )
        detail = (
            "No worker has reported progress; queued ingestion jobs are not being processed."
            if liveness.state == "never_seen"
            else f"No worker has reported progress in the last {minutes} minutes."
        )
        return ComponentStatus(
            component="sec_worker",
            label="SEC ingestion",
            state="unavailable",
            detail=detail,
            checked_at=checked,
        )

    def system_status(self) -> SystemStatus:
        providers = self._providers
        models = providers.chat_configured and providers.embeddings_configured
        components = [
            self._database_status(),
            self._configured(
                "model_endpoint",
                "Model services",
                models,
                "Chat and embedding services are configured (reachability is not probed).",
            ),
            self._configured(
                "vector_store",
                "Retrieval index",
                providers.vector_store_configured,
                "The retrieval index service is configured (reachability is not probed).",
            ),
            self._configured(
                "object_store",
                "Artifact storage",
                providers.object_store_configured,
                "Artifact storage is configured"
                + ("." if providers.object_store_writes_authorized else "; writes are disabled."),
            ),
            self._sec_worker_status(),
        ]
        reasons: list[str] = []
        if not models:
            reasons.append("the model services are not configured")
        if not providers.vector_store_configured:
            reasons.append("the retrieval index is not configured")
        if not self._serving_index_known():
            reasons.append("no retrieval index is serving yet")
        database_ok = components[0].state in ("available", "not_configured")
        return SystemStatus(
            mode=self._mode,
            components=components,
            chat_available=not reasons,
            chat_unavailable_reason=(
                ("Research chat is unavailable: " + "; ".join(reasons) + ".")[:300]
                if reasons
                else None
            ),
            calculations_available=database_ok,
            catalogue_as_of=self._catalogue_as_of(),
            contract_version=CONTRACT_VERSION,
        )

    def ready(self) -> tuple[bool, SystemStatus]:
        """Readiness: the process can serve requests (the database, if configured, answers)."""
        status = self.system_status()
        return status.components[0].state in ("available", "not_configured"), status


class VisitorAdvisory:
    """The versioned visitor advisory and data-handling notice (draft until owner approval)."""

    def __init__(self, document: dict[str, Any]) -> None:
        version = document.get("version")
        statements = document.get("statements")
        acceptance = document.get("acceptance")
        if not isinstance(version, str) or not version:
            raise ValueError("the advisory needs a version")
        if not isinstance(statements, list) or not statements:
            raise ValueError("the advisory needs statements")
        if not isinstance(acceptance, dict) or acceptance.get("required") is not True:
            raise ValueError("the advisory must require explicit acceptance")
        self._document = document

    @classmethod
    def load(cls, path: Path = ADVISORY_PATH) -> VisitorAdvisory:
        with path.open(encoding="utf-8") as handle:
            document = yaml.safe_load(handle)
        if not isinstance(document, dict):
            raise TypeError("the advisory file is not a mapping")
        return cls(document)

    @property
    def version(self) -> str:
        return str(self._document["version"])

    def structured_view(self) -> dict[str, Any]:
        """``public_view`` plus statement headings, processors and collected data (public API v1)."""
        document = self._document
        view = self.public_view()
        view["statements"] = [
            {"id": item.get("id"), "heading": item.get("heading"), "text": item.get("text")}
            for item in document["statements"]
            if isinstance(item, dict)
        ]
        view["processors"] = [
            {"name": item.get("name"), "role": item.get("role"), "receives": item.get("receives")}
            for item in document.get("processors") or []
            if isinstance(item, dict)
        ]
        view["collected_data"] = [str(item) for item in document.get("collected_data") or []]
        return view

    def public_view(self) -> dict[str, Any]:
        """What visitors see: text and verification flags, not the internal code references."""
        document = self._document
        return {
            "version": document["version"],
            "status": document.get("status", "draft"),
            "title": document.get("title", ""),
            "summary": document.get("summary", ""),
            "statements": [
                {"id": item.get("id"), "text": item.get("text")}
                for item in document["statements"]
                if isinstance(item, dict)
            ],
            "acceptance_label": document["acceptance"].get("label", ""),
            "verification": dict(document.get("verification") or {}),
        }


__all__ = [
    "ADVISORY_PATH",
    "ProviderConfiguration",
    "SystemStatusService",
    "VisitorAdvisory",
]
