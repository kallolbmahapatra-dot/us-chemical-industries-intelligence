"""``filing_registry_lookup`` (F §5): the latest indexed filings per issuer.

Used for "latest" questions: a ``hybrid_retrieve`` step that depends on this step is restricted to
the accessions found here (H §5 "Latest questions").
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from cii.agents.tools.context import PLANNER_FORMS, ToolDeps, ToolScope
from cii.contracts.enums import FormFamily, ToolName
from cii.contracts.filing import FilingQuery
from cii.contracts.tools import FilingLookupArgs, FilingLookupResult, PlannerFilingLookupArgs

TOOL = ToolName.filing_registry_lookup


def build(args: Mapping[str, Any], scope: ToolScope) -> FilingLookupArgs:
    planner = PlannerFilingLookupArgs.model_validate(args)
    refs = scope.issuers(planner.issuer_ciks)
    forms = [PLANNER_FORMS[form] for form in planner.form_families]
    return FilingLookupArgs(
        issuer_ids=[ref.issuer_id for ref in refs][:5],
        form_families=forms or [FormFamily.form_10k, FormFamily.form_10q],
        filing_date_from=scope.filters.filing_date_from,
        filing_date_to=scope.filters.filing_date_to,
        latest_n=planner.latest_n,
        only_indexed=True,
    )


def run(args: FilingLookupArgs, deps: ToolDeps) -> FilingLookupResult:
    filings = []
    for issuer_id in args.issuer_ids:
        filings.extend(
            deps.registry.list_filings(
                FilingQuery(
                    issuer_ids=[issuer_id],
                    form_families=list(args.form_families),
                    filing_date_from=args.filing_date_from,
                    filing_date_to=args.filing_date_to,
                    report_period_from=args.report_period_from,
                    report_period_to=args.report_period_to,
                    only_indexed=args.only_indexed,
                    limit=args.latest_n,
                )
            )
        )
    return FilingLookupResult(filings=filings)


__all__ = ["TOOL", "build", "run"]
