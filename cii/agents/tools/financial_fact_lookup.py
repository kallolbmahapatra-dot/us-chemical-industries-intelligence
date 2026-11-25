"""``financial_fact_lookup`` (F §5; H §10.5-§10.6): one reported XBRL fact for a period.

The period is resolved by ``PeriodResolver`` and the fact chosen by ``FactSelector`` with the
catalogue default policy for the period basis when none is given (metric catalogue ``defaults``:
FY -> latest annual report basis; Q, YTD and instants -> latest quarterly report basis).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from cii.agents.tools.context import ToolDeps, ToolScope
from cii.contracts.enums import ErrorCode, FactSelectionPolicy, PeriodBasis, ToolName
from cii.contracts.errors import FactsError
from cii.contracts.facts import FactSelection, FactSelectionRequest
from cii.contracts.tools import FactLookupArgs, PlannerFactLookupArgs

TOOL = ToolName.financial_fact_lookup


def build(args: Mapping[str, Any], scope: ToolScope) -> FactLookupArgs:
    planner = PlannerFactLookupArgs.model_validate(args)
    ref = scope.issuer(planner.issuer_cik)
    return FactLookupArgs(
        issuer_id=ref.issuer_id, concept_group=planner.concept_group, period=planner.period
    )


def default_policy(basis: PeriodBasis) -> FactSelectionPolicy:
    if basis is PeriodBasis.FY:
        return FactSelectionPolicy.latest_annual_report_basis
    return FactSelectionPolicy.latest_quarterly_report_basis


def run(args: FactLookupArgs, deps: ToolDeps) -> FactSelection:
    if deps.facts is None or deps.periods is None or args.concept_group is None:
        raise FactsError(
            ErrorCode.FACTS_NOT_AVAILABLE,
            retryable=False,
            user_message="Reported facts are not available for this request.",
            details={"reason": "fact_lookup_not_configured"},
        )
    resolved = deps.periods.resolve(args.issuer_id, args.period)
    return deps.facts.select(
        FactSelectionRequest(
            issuer_id=args.issuer_id,
            concept_group=args.concept_group,
            period=resolved,
            policy=args.policy or default_policy(resolved.basis),
            basis_accession=resolved.basis_accession,
        )
    )


__all__ = ["TOOL", "build", "default_policy", "run"]
