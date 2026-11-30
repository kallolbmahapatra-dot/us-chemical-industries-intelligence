"""``hybrid_retrieve`` (F §5; H §5): planner arguments -> ``RetrievalRequest``, and broadening.

* Only issuers whose research readiness is ``indexed`` are retrieved (H §6 "Readiness"); the
  executor warns ``NOT_INDEXED`` for the others.
* Session filters (dates, fiscal years, amendments, forms) are applied; planner filters narrow.
* Industry research: one retrieval across the scope, ``per_issuer_min = 1`` and
  ``final_k = industry_final_k(n)``; comparisons retrieve per issuer with ``final_k = 4``.
* ``broaden`` is the executor's single ``b1`` retry: no section, report-period or accession filter
  and no planner-added date or fiscal-year filter (the visitor's own filters stay), k x 2.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from cii.agents.tools.base import input_error
from cii.agents.tools.context import PLANNER_FORMS, ToolDeps, ToolScope
from cii.contracts.agent import QueryFilters, industry_final_k
from cii.contracts.enums import Intent, ToolName
from cii.contracts.retrieval import RetrievalFilters, RetrievalRequest, RetrievalResult
from cii.contracts.tools import PlannerRetrieveArgs

TOOL = ToolName.hybrid_retrieve
DEFAULT_FINAL_K = 8
COMPARISON_FINAL_K = 4


def build(
    args: Mapping[str, Any], scope: ToolScope, *, depends_on: Sequence[str] = ()
) -> RetrievalRequest:
    planner = PlannerRetrieveArgs.model_validate(args)
    refs = scope.issuers(planner.issuer_ciks)
    indexed = [ref for ref in refs if scope.ready(ref.issuer_id, "indexed")]
    if not indexed:
        raise input_error("None of the requested issuers has indexed filings.", reason="not_indexed")
    issuer_ids = [ref.issuer_id for ref in indexed]
    forms = (
        [PLANNER_FORMS[form] for form in planner.form_families]
        if planner.form_families
        else scope.filters.form_families
    )
    accessions = sorted(
        {
            filing.accession_number
            for step in depends_on
            for filing in scope.dependency_filings.get(step, [])
            if any(link.issuer_id in issuer_ids for link in filing.linked_issuers)
        }
    )
    if scope.intent is Intent.industry_research:
        final_k, per_issuer_min = industry_final_k(len(issuer_ids)), 1
    elif scope.intent is Intent.comparison and len(issuer_ids) == 1:
        final_k, per_issuer_min = COMPARISON_FINAL_K, 0
    else:
        final_k, per_issuer_min = DEFAULT_FINAL_K, 0
    # When an earlier step already chose the filings (e.g. "the latest 10-K" from
    # filing_registry_lookup), those accessions define the target and a fiscal year the planner adds
    # can only contradict them: live run 2026-11-28 planned "latest annual report" and then filtered
    # retrieval to fiscal 2024 although the latest 10-K was fiscal 2025, which left no passages.
    # The visitor's own fiscal-year filter still applies.
    planner_years = None if accessions else planner.fiscal_years
    fiscal_years = planner_years or scope.filters.fiscal_years or None
    return RetrievalRequest(
        query_text=planner.query_text,
        filters=RetrievalFilters(
            issuer_ids=issuer_ids,
            form_families=forms or None,
            include_amendments=scope.filters.include_amendments,
            filing_date_from=scope.filters.filing_date_from,
            filing_date_to=scope.filters.filing_date_to,
            fiscal_years=fiscal_years,
            section_codes=planner.section_codes or None,
            accessions=accessions or None,
        ),
        final_k=min(final_k, 30),
        per_issuer_min=min(per_issuer_min, 5),
    )


def broaden(req: RetrievalRequest, visitor: QueryFilters | None = None) -> RetrievalRequest:
    """Drop the planner's narrowing filters; the visitor's own date and fiscal-year filters stay."""
    filters = req.filters.model_copy(
        update={
            "section_codes": None,
            "filing_date_from": visitor.filing_date_from if visitor else None,
            "filing_date_to": visitor.filing_date_to if visitor else None,
            "report_period_from": None,
            "report_period_to": None,
            "fiscal_years": (visitor.fiscal_years or None) if visitor else None,
            "accessions": None,
        }
    )
    return req.model_copy(
        update={
            "filters": filters,
            "final_k": min(req.final_k * 2, 30),
            "dense_k": min(req.dense_k * 2, 200),
            "lexical_k": min(req.lexical_k * 2, 200),
        }
    )


def run(args: RetrievalRequest, deps: ToolDeps) -> RetrievalResult:
    return deps.retriever.retrieve(args)


def insufficient(result: RetrievalResult) -> bool:
    return not result.sufficiency.sufficient or not result.items


__all__ = ["TOOL", "broaden", "build", "insufficient", "run"]
