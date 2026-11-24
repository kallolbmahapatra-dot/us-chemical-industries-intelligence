"""Deterministic demo implementations of the app services over a SYNTHETIC dataset (no I/O)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from cii.app_services.bundle import ServiceBundle
from cii.contracts.app_views import ServiceMode

from .dataset import load_dataset
from .research import DemoResearchService
from .services import (
    DemoCatalogueService,
    DemoFinanceService,
    DemoLineageService,
    DemoScenario,
    DemoSystemStatusService,
)


def build_demo_bundle(clock: Callable[[], datetime]) -> ServiceBundle:
    ds = load_dataset()
    scenario = DemoScenario()
    research = DemoResearchService(ds, scenario, clock)
    finance = DemoFinanceService(ds, clock)
    return ServiceBundle(
        mode=ServiceMode.DEMO,
        catalogue=DemoCatalogueService(ds),
        research=research,
        finance=finance,
        research_stream=research,
        research_history=research,
        metrics=finance,
        lineage=DemoLineageService(ds),
        status=DemoSystemStatusService(scenario),
        demo_scenario=scenario,
    )


__all__ = ["DemoScenario", "build_demo_bundle"]
