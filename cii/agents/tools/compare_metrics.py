"""``compare_metrics`` (F §5; H §11.5): metrics for 2-5 issuers through ``CalculationEngine``."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from cii.agents.tools.context import ToolDeps, ToolScope
from cii.contracts.calc import ComparisonRequest, ComparisonResult
from cii.contracts.enums import ToolName
from cii.contracts.tools import PlannerCompareArgs

TOOL = ToolName.compare_metrics


def build(args: Mapping[str, Any], scope: ToolScope) -> ComparisonRequest:
    planner = PlannerCompareArgs.model_validate(args)
    refs = scope.issuers(planner.issuer_ciks)
    return ComparisonRequest(
        metric_ids=list(dict.fromkeys(planner.metric_ids)),
        issuer_ids=[ref.issuer_id for ref in refs],
        period=planner.period,
    )


def run(args: ComparisonRequest, deps: ToolDeps) -> ComparisonResult:
    return deps.engine.compare(args)


__all__ = ["TOOL", "build", "run"]
