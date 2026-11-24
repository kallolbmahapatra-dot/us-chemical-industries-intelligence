"""Composition root for the UI: builds the application services for the configured mode.

`CII_SERVICE_MODE=demo` (default) wires deterministic synthetic implementations. `live` is reserved for the
real services (catalogue, registry, retrieval, finance, agents) and is not implemented in UI-01; selecting it
fails loudly instead of silently falling back to demo data.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from cii.app_services.api import (
    CatalogueAppService,
    FinanceAppService,
    LineageAppService,
    MetricCatalogueAppService,
    ResearchAppService,
    ResearchHistoryAppService,
    StreamingResearchAppService,
    SystemStatusAppService,
)
from cii.contracts.app_views import ServiceMode


class ServiceModeError(RuntimeError):
    """Raised when the requested service mode cannot be built."""


@dataclass(frozen=True)
class ServiceBundle:
    mode: ServiceMode
    catalogue: CatalogueAppService
    research: ResearchAppService
    finance: FinanceAppService
    # Proposed extensions (None when an implementation does not provide them).
    research_stream: StreamingResearchAppService | None
    research_history: ResearchHistoryAppService | None
    metrics: MetricCatalogueAppService | None
    lineage: LineageAppService | None
    status: SystemStatusAppService | None
    # Demo-only switches for simulated degraded states (J §10); None outside demo mode.
    demo_scenario: object | None = None


def _utc_now() -> datetime:
    return datetime.now(UTC)


def resolve_mode(raw: str | None = None) -> ServiceMode:
    value = (raw if raw is not None else os.environ.get("CII_SERVICE_MODE", "demo")).strip().lower()
    try:
        return ServiceMode(value)
    except ValueError as exc:
        raise ServiceModeError(f"Unknown CII_SERVICE_MODE {value!r}; expected 'demo' or 'live'.") from exc


def build_services(mode: ServiceMode | None = None, *, clock: Callable[[], datetime] = _utc_now) -> ServiceBundle:
    mode = mode or resolve_mode()
    if mode == ServiceMode.LIVE:
        raise ServiceModeError(
            "Live application services are not implemented yet (UI-01 ships demo services only). "
            "Unset CII_SERVICE_MODE or set it to 'demo'."
        )
    from cii.app_services.demo import build_demo_bundle

    return build_demo_bundle(clock)
