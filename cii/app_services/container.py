"""The set of facades the HTTP layer uses, built by ``cii.app_services.composition``."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from cii.app_services.catalogue import CatalogueAppService, FinanceAppService
from cii.app_services.research import ResearchAppService
from cii.app_services.sessions import VisitorSessionService
from cii.app_services.status import SystemStatusService, VisitorAdvisory


@dataclass(frozen=True, slots=True)
class ApiLimits:
    """Public-access limits (ADR-0017 D-01), from ``Settings``."""

    max_request_bytes: int = 32768
    requests_per_minute: int = 60
    trusted_proxy_hops: int = 0
    cors_origins: tuple[str, ...] = ()
    request_timeout_s: float = 30.0
    event_stream_max_s: float = 180.0
    limiter_secret: str | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class ServiceContainer:
    sessions: VisitorSessionService
    advisory: VisitorAdvisory
    catalogue: CatalogueAppService
    finance: FinanceAppService
    research: ResearchAppService
    status: SystemStatusService
    limits: ApiLimits = field(default_factory=ApiLimits)
    expose_docs: bool = True
    on_shutdown: tuple[Callable[[], None], ...] = ()


__all__ = ["ApiLimits", "ServiceContainer"]
