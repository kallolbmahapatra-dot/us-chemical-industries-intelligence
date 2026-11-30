"""Public interface of ``cii.finance`` (F §2.6): metric catalogue, periods, calculations.

No model call and no binary float anywhere in this module (F §1; conventions §5). It owns
``calculation_result`` and ``calculation_input``.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable
from uuid import UUID

from cii.contracts.calc import (
    CalculationRequest,
    CalculationResult,
    ComparisonRequest,
    ComparisonResult,
    MetricDefinition,
)
from cii.contracts.facts import PeriodSpec, ResolvedPeriod


@runtime_checkable
class MetricCatalogue(Protocol):
    def get(self, metric_id: str) -> MetricDefinition: ...

    def list(self) -> list[MetricDefinition]: ...


@runtime_checkable
class PeriodResolver(Protocol):
    def resolve(self, issuer_id: UUID, spec: PeriodSpec) -> ResolvedPeriod: ...


@runtime_checkable
class CalculationEngine(Protocol):
    def calculate(self, req: CalculationRequest) -> CalculationResult: ...

    def compare(self, req: ComparisonRequest) -> ComparisonResult: ...


__all__ = ["CalculationEngine", "MetricCatalogue", "PeriodResolver"]
