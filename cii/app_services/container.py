"""The set of facades the HTTP layer uses, built by ``cii.app_services.composition``."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from cii.app_services.catalogue import CatalogueAppService, FinanceAppService
from cii.app_services.public_views import PublicReadService
from cii.app_services.research import ResearchAppService
from cii.app_services.sessions import VisitorSessionService
from cii.app_services.status import SystemStatusService, VisitorAdvisory
from cii.contracts.app_views import ServiceMode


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
    # Per-session research question limit (I §4.2; A6 values pending owner approval).
    questions_per_hour: int = 20
    # How long a client may poll one research run: the agent's 90 s run deadline times the queue
    # depth the runner allows ahead of a run (8 active on 2 workers), plus a margin.
    research_poll_deadline_s: int = 390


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
    # Read views of the canonical public API v1 (ADR-0018); None in harnesses that only exercise
    # the internal routes, in which case the public routes answer 503.
    public: PublicReadService | None = None
    # Mount the backend's original routes under /api/internal/v1 (not part of the public
    # contract). On by default only for local and test (CII_API_INTERNAL_ROUTES_ENABLED).
    internal_routes_enabled: bool = True
    # demo: synthetic providers and data; public responses are labelled demo_fixture (ADR-0018).
    service_mode: ServiceMode = ServiceMode.live


__all__ = ["ApiLimits", "ServiceContainer"]
