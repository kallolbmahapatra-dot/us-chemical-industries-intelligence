"""``calculate_metric`` (F §5; H §11): one deterministic metric through ``CalculationEngine``."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from cii.agents.tools.context import ToolDeps, ToolScope
from cii.contracts.calc import CalculationRequest, CalculationResult
from cii.contracts.enums import ToolName
from cii.contracts.tools import PlannerCalculateArgs

TOOL = ToolName.calculate_metric


def build(args: Mapping[str, Any], scope: ToolScope) -> CalculationRequest:
    planner = PlannerCalculateArgs.model_validate(args)
    ref = scope.issuer(planner.issuer_cik)
    return CalculationRequest(metric_id=planner.metric_id, issuer_id=ref.issuer_id, period=planner.period)


def run(args: CalculationRequest, deps: ToolDeps) -> CalculationResult:
    return deps.engine.calculate(args)


__all__ = ["TOOL", "build", "run"]
