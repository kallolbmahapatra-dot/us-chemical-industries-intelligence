"""``executor`` (I §4.4, §6; F §5; H §5-§6; K §5.2): deterministic tool dispatch.

* Steps run sequentially in topological order (``depends_on``; ties in plan order).
* Planner args become tool requests (CIK -> issuer, session filters, ``final_k`` and per-issuer
  settings); a step whose args cannot become a valid request is recorded as an error without a
  dispatch.
* Every dispatch uses the tool's timeout; a retryable error is retried once (``s{n}r``); an
  insufficient retrieval is retried once with broadened filters (``b1``, ``EVIDENCE_BROADENED``).
  At most ``max_tool_calls = 8`` dispatches (``s*``, ``s*r``, ``b1``); excess steps are ``skipped``.
  The executor stops dispatching when its 45 s budget or the run deadline is spent.
* Evidence labels ``E1…En`` follow plan step order, then result order. Evidence is sanitized
  (``EvidenceSanitizer``) before it enters the state; the unsanitized items are kept in the run
  context for citation validation only.
* Outcome: at least one usable evidence item or calculation → ``synthesizer``; a ``help`` plan →
  ``finalize`` (``completed``, deterministic help text); otherwise → ``finalize`` (``abstained``)
  with the collected reasons. The executor never raises for a tool failure (F §6 rule 3).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import UUID

from pydantic import ValidationError

from cii.agents.evidence import question_is_about_embedded_text
from cii.agents.nodes.common import AgentServices, error_record, remember_entries, terminal
from cii.agents.planning import EVIDENCE_PURPOSE, STATEMENT_SECTIONS, search_text
from cii.agents.quotes import evidence_query, figures_in_filing_format
from cii.agents.runtime import RunContext
from cii.agents.tools import (
    calculate_metric,
    catalogue_lookup,
    compare_metrics,
    filing_registry_lookup,
    financial_fact_lookup,
    hybrid_retrieve,
)
from cii.agents.tools.base import model_warnings
from cii.agents.tools.context import ToolScope
from cii.contracts.agent import AgentState, ErrorRecord, PlanStep, QueryFilters, ToolCallRecord
from cii.contracts.app_views import ProgressStage
from cii.contracts.calc import CalculationResult, ComparisonResult
from cii.contracts.calc_labels import SUBSTITUTES, lacks_operating_income
from cii.contracts.data_warning import DataWarning
from cii.contracts.enums import ErrorCode, EvidenceKind, Intent, RunStatus, ToolName, WarningCode
from cii.contracts.errors import CIIError
from cii.contracts.facts import FactSelection
from cii.contracts.filing import Filing
from cii.contracts.issuer import CatalogueEntry
from cii.contracts.retrieval import EvidenceItem, RetrievalRequest, RetrievalResult
from cii.contracts.tools import CatalogueLookupResult, FilingLookupResult, ToolResponse

_MODULES: dict[ToolName, Any] = {
    ToolName.catalogue_lookup: catalogue_lookup,
    ToolName.filing_registry_lookup: filing_registry_lookup,
    ToolName.hybrid_retrieve: hybrid_retrieve,
    ToolName.financial_fact_lookup: financial_fact_lookup,
    ToolName.calculate_metric: calculate_metric,
    ToolName.compare_metrics: compare_metrics,
}
_CALC_TOOLS = (ToolName.calculate_metric, ToolName.compare_metrics)
_BROADEN_CODES = (ErrorCode.RETRIEVAL_INSUFFICIENT, ErrorCode.RETRIEVAL_EMPTY)
_PLACEHOLDER = "E0"


def topological(steps: list[PlanStep]) -> list[PlanStep]:
    done: set[str] = set()
    ordered: list[PlanStep] = []
    pending = list(steps)
    while pending:
        progressed = False
        for step in list(pending):
            if all(dep in done for dep in step.depends_on):
                ordered.append(step)
                done.add(step.step_id)
                pending.remove(step)
                progressed = True
        if not progressed:  # validated plans cannot cycle; keep plan order defensively
            ordered.extend(pending)
            break
    return ordered


def _record(response: ToolResponse[Any], call_id: str) -> ToolCallRecord:
    code = response.error.code if response.error is not None else None
    status = "timeout" if code is ErrorCode.TOOL_TIMEOUT else response.status
    return ToolCallRecord(
        call_id=call_id,
        tool=response.tool,
        status=status,
        duration_ms=response.duration_ms,
        error_code=code,
        result_ref=None,
    )


class _Run:
    """Bookkeeping of one executor pass."""

    def __init__(self, state: AgentState, services: AgentServices, run: RunContext) -> None:
        self.state = state
        self.services = services
        self.run = run
        self.used = state.tool_calls_used
        self.records: list[tuple[ToolCallRecord, str | None]] = []  # (record, step that owns items)
        self.items: dict[str, list[EvidenceItem]] = {}
        self.calculations: list[CalculationResult] = []
        self.warnings: list[DataWarning] = list(state.warnings)
        self.errors: list[ErrorRecord] = list(state.errors)
        self.broadened = False
        self.calc_started = False
        self.filings: dict[str, list[Filing]] = {}
        self.started = services.clock.now()

    def warn(self, code: WarningCode, message: str, issuer_id: UUID | None = None) -> None:
        warning = DataWarning(code=code, message=message[:300], issuer_id=issuer_id)
        if warning not in self.warnings:
            self.warnings.append(warning)

    def fail(self, code: ErrorCode, message: str, *, retryable: bool = False) -> None:
        self.errors.append(
            error_record(self.services, "executor", code, message, retryable=retryable)
        )
        if code not in self.run.abstain_reasons:
            self.run.abstain_reasons.append(code)

    def can_dispatch(self) -> bool:
        if self.used >= self.state.max_tool_calls:
            return False
        if self.run.remaining_s(self.services.clock) <= 0:
            return False
        elapsed = (self.services.clock.now() - self.started).total_seconds()
        return elapsed < self.services.config.executor_budget_s

    def dispatch(
        self, tool: ToolName, call_id: str, args: Any, owner: str | None,
        *, partial: Callable[[Any], bool] | None = None,
    ) -> ToolResponse[Any]:
        module = _MODULES[tool]
        timeout = float(self.services.config.tool_timeout_s[tool])
        response = self.services.dispatcher.dispatch(
            tool,
            call_id,
            timeout,
            lambda: module.run(args, self.services.tools),
            warnings=model_warnings,
            partial=partial,
        )
        self.used += 1
        record = _record(response, call_id)
        self.records.append((record, owner))
        self.run.node.tool_calls.append(record)
        for warning in response.warnings:
            if warning not in self.warnings:
                self.warnings.append(warning)
        return response


def _retrieval_partial(data: Any) -> bool:
    return isinstance(data, RetrievalResult) and hybrid_retrieve.insufficient(data) and bool(data.items)


def _execute_step(ex: _Run, step: PlanStep, scope: ToolScope) -> None:
    tool = ToolName(step.tool)
    module = _MODULES[tool]
    if not ex.can_dispatch():
        record = ToolCallRecord(
            call_id=step.step_id, tool=tool, status="skipped", duration_ms=0, error_code=None,
            result_ref=None,
        )
        ex.records.append((record, None))
        ex.run.node.tool_calls.append(record)
        return
    if tool in _CALC_TOOLS and not ex.calc_started:
        ex.calc_started = True
        ex.run.progress.emit(ProgressStage.calculating, "started")
    args: Any = None
    build_error: tuple[ErrorCode, str] | None = None
    try:
        if tool is ToolName.hybrid_retrieve:
            args = module.build(_with_figures(ex, step, scope), scope, depends_on=step.depends_on)
        else:
            args = module.build(step.args, scope)
    except CIIError as exc:
        build_error = (exc.code, exc.user_message)
        if exc.details.get("reason") == "not_indexed":
            for cik in step.args.get("issuer_ciks", []) or []:  # type: ignore[union-attr]
                ref = scope.by_cik.get(str(cik))
                if ref is not None:
                    ex.warn(WarningCode.NOT_INDEXED, "This issuer has no indexed filings.", ref.issuer_id)
    except ValidationError:
        build_error = (ErrorCode.TOOL_INPUT_INVALID, "The step arguments are invalid.")
    if build_error is not None:
        record = ToolCallRecord(
            call_id=step.step_id, tool=tool, status="error", duration_ms=0,
            error_code=build_error[0], result_ref=None,
        )
        ex.records.append((record, None))
        ex.run.node.tool_calls.append(record)
        ex.fail(build_error[0], build_error[1])
        return
    if tool is ToolName.hybrid_retrieve:
        for cik in step.args.get("issuer_ciks", []) or []:  # type: ignore[union-attr]
            ref = scope.by_cik.get(str(cik))
            if ref is not None and not scope.ready(ref.issuer_id, "indexed"):
                ex.warn(WarningCode.NOT_INDEXED, "This issuer has no indexed filings.", ref.issuer_id)

    partial = _retrieval_partial if tool is ToolName.hybrid_retrieve else None
    response = ex.dispatch(tool, step.step_id, args, step.step_id, partial=partial)
    retried = False
    if response.error is not None and response.error.retryable and ex.can_dispatch():
        response = ex.dispatch(tool, f"{step.step_id}r", args, step.step_id, partial=partial)
        retried = True

    if tool is ToolName.hybrid_retrieve:
        response = _maybe_broaden(ex, step, args, response)
    if response.error is not None:
        if tool in _CALC_TOOLS:
            _disclose_failed_calculation(ex, step, scope, response.error.code)
        ex.fail(response.error.code, response.error.message, retryable=response.error.retryable)
        return
    _collect(ex, step, tool, response.data)
    if tool in _CALC_TOOLS and not retried:  # s{n}r is the step's one further dispatch
        _substitute(ex, step, tool, response.data, scope)


def availability_check_text(entry: CatalogueEntry) -> str:
    """What an overdue availability check means, with its dates (6.6, 2026-12-02).

    The warning said "The availability data for this issuer is stale." whenever the last SEC availability
    check was older than 48 hours, although no newer filing existed (none of the 107 research-ready issuers
    had filed a 10-K, 10-K/A or 10-Q since the 2026-11-30 refresh). The check's age is not the data's age:
    the text says when the check ran, what was loaded, and what an overdue check can miss."""
    checked = f"on {entry.last_success_at.strftime('%Y-%m-%d %H:%M')} UTC" if entry.last_success_at else "not yet"
    latest = (
        f" (latest: {entry.latest_tracked_form} filed {entry.latest_tracked_filing_date.isoformat()})"
        if entry.latest_tracked_form and entry.latest_tracked_filing_date
        else ""
    )
    return (
        f"SEC filing availability was last checked {checked}, more than 48 hours ago, so a filing made since then "
        f"would not be included yet. The figures and passages shown come from the filings already loaded{latest}."
    )[:300]


def _with_figures(ex: _Run, step: PlanStep, scope: ToolScope) -> Any:
    """An evidence step's arguments with the issuer's calculation figures added to its search (6.3).

    The calculation steps of the plan come first, so their results are known here. "39,968" (Dow's
    FY2025 net sales in millions) ranks the income statement and the MD&A discussion of results above
    the income-tax note that "income before income taxes" alone ranked first (live 2026-12-02)."""
    if not step.purpose.startswith(EVIDENCE_PURPOSE) or not isinstance(step.args.get("query_text"), str):
        return step.args
    ciks = step.args.get("issuer_ciks") or []
    issuer_ids = [ref.issuer_id for cik in ciks if (ref := scope.by_cik.get(str(cik))) is not None]  # type: ignore[union-attr]
    figures = [f for issuer_id in issuer_ids for f in figures_in_filing_format(ex.calculations, issuer_id)]
    if not figures:
        return step.args
    return {**step.args, "query_text": evidence_query(str(step.args["query_text"]), figures)}


# A metric the issuer cannot have because it reports no operating income line (Dow Inc. never tags
# us-gaap:OperatingIncomeLoss; Eastman Chemical stopped in fiscal 2018) is followed by the closest
# measure both report, in one further dispatch of the same step (``s{n}r``). The substitute is a
# different metric with its own name, never relabelled as operating income or margin
# (``cii/finance/supplementary_substitute_metrics.v1.yaml``); the answer says once, in its limitations,
# what was shown instead (``cii.agents.answer``).


def _lacks_reported_input(calc: CalculationResult) -> bool:
    return calc.value is None and any(item.fact is None and item.concept_group for item in calc.trace.inputs)


def _substitute(ex: _Run, step: PlanStep, tool: ToolName, data: Any, scope: ToolScope) -> None:
    cells = data.cells if isinstance(data, ComparisonResult) else [data] if isinstance(data, CalculationResult) else []
    failed = [
        cell
        for cell in cells
        if isinstance(cell, CalculationResult) and cell.metric_id in SUBSTITUTES and lacks_operating_income(cell)
    ]
    if not failed:
        _filing_text_instead(ex, step, cells, scope)
        return
    if not ex.can_dispatch():
        return
    metrics = list(dict.fromkeys(SUBSTITUTES[cell.metric_id] for cell in failed))
    planned = {str(step.args.get("metric_id"))} | {str(m) for m in step.args.get("metric_ids") or []}  # type: ignore[union-attr]
    metrics = [metric for metric in metrics if metric not in planned]
    known = set(ex.run.metric_names)
    if known:
        metrics = [metric for metric in metrics if metric in known]
    if not metrics:
        return
    if tool is ToolName.compare_metrics:
        # like for like: the substitute is compared for every issuer of the comparison
        args: dict[str, Any] = {**step.args, "metric_ids": metrics}
    else:
        args = {**step.args, "metric_id": metrics[0]}
    module = _MODULES[tool]
    try:
        request = module.build(args, scope)
    except (CIIError, ValidationError):
        return
    response = ex.dispatch(tool, f"{step.step_id}r", request, step.step_id)
    if response.error is not None:
        return
    _collect(ex, step, tool, response.data)


def _filing_text_instead(ex: _Run, step: PlanStep, cells: list[Any], scope: ToolScope) -> None:
    """A metric without its reported XBRL value and without a defined substitute: retrieve the filing
    passages that state it, in the step's one further dispatch (``s{n}r``). Live 2026-12-02: Dow tags
    its debt as LongTermDebtAndCapitalLeaseObligations, which the debt definition does not read, and
    "What was its total debt?" abstained although the 10-K states the figure. The passages are cited
    as filing text; the metric itself stays "not available" with its reason."""
    failed = [cell for cell in cells if isinstance(cell, CalculationResult) and _lacks_reported_input(cell)]
    if not failed or not ex.can_dispatch():
        return
    issuers = list(dict.fromkeys(cell.issuer_id for cell in failed))
    ciks = [ref.cik for ref in scope.by_cik.values() if ref.issuer_id in issuers]
    if not ciks:
        return
    args = {
        "query_text": search_text([cell.metric_id for cell in failed]),
        "issuer_ciks": ciks[:5],
        "section_codes": list(STATEMENT_SECTIONS),
    }
    try:
        request = hybrid_retrieve.build(args, scope, depends_on=[])
    except (CIIError, ValidationError):
        return
    response = ex.dispatch(ToolName.hybrid_retrieve, f"{step.step_id}r", request, step.step_id)
    if response.error is None and isinstance(response.data, RetrievalResult) and response.data.items:
        _collect(ex, step, ToolName.hybrid_retrieve, response.data)


_PERIOD_TEXT = {
    "latest_fy": "the latest fiscal year",
    "latest_quarter": "the latest quarter",
    "latest_instant": "the latest balance-sheet date",
}
_NO_FACTS = (ErrorCode.CALC_MISSING_INPUT, ErrorCode.FACTS_NOT_AVAILABLE)


def _period_text(period: Any) -> str:
    spec = period if isinstance(period, dict) else {}
    kind, year = spec.get("kind"), spec.get("fiscal_year")
    if kind == "fiscal_year" and year:
        return f"fiscal {year}"
    if kind == "fiscal_quarter" and year:
        return f"fiscal {year} Q{spec.get('fiscal_quarter')}"
    if kind == "as_of" and spec.get("as_of"):
        return f"as of {spec['as_of']}"
    return _PERIOD_TEXT.get(str(kind), "the requested period")


def _disclose_failed_calculation(ex: _Run, step: PlanStep, scope: ToolScope, code: ErrorCode) -> None:
    """A calculation step that fails leaves no evidence item, so a completed answer would omit the
    metric without a word ("fiscal 2018 and fiscal 2025" answered with fiscal 2025 alone). The warning
    is shown as a missing-evidence statement; deterministic text from the plan step, never model text.
    """
    metric_ids = step.args.get("metric_ids")
    ids = [str(step.args["metric_id"])] if isinstance(step.args.get("metric_id"), str) else (
        [str(item) for item in metric_ids] if isinstance(metric_ids, list) else []
    )
    names = ", ".join(ex.run.metric_names.get(metric, metric) for metric in ids) or "A requested metric"
    ciks = step.args.get("issuer_ciks")
    cik_list = [str(step.args["issuer_cik"])] if step.args.get("issuer_cik") is not None else (
        [str(cik) for cik in ciks] if isinstance(ciks, list) else []
    )
    refs = [ref for ref in (scope.by_cik.get(cik) for cik in cik_list) if ref is not None]
    who = ", ".join(ref.name for ref in refs)
    reason = (
        "the reported XBRL values it needs are not available for that period"
        if code in _NO_FACTS
        else "the calculation could not be completed"
    )
    subject = f"{names}, {who}" if who else names
    ex.warn(
        WarningCode.FACTS_MISSING,
        f"{subject}, {_period_text(step.args.get('period'))}: not calculated; {reason}.",
        refs[0].issuer_id if len(refs) == 1 else None,
    )


def _maybe_broaden(
    ex: _Run, step: PlanStep, args: RetrievalRequest, response: ToolResponse[Any]
) -> ToolResponse[Any]:
    data = response.data
    # The retrieval service broadens on its own, but only its section and date filters; it keeps
    # the fiscal-year, report-period and accession filters that this ``b1`` retry drops. Its
    # ``broadened`` flag therefore stops ``b1`` only when ``b1`` would change nothing more.
    insufficient = (response.error is not None and response.error.code in _BROADEN_CODES) or (
        isinstance(data, RetrievalResult)
        and hybrid_retrieve.insufficient(data)
        and (not data.diagnostics.broadened or _beyond_service_broadening(args, ex.state.filters))
    )
    if not insufficient or ex.broadened or not ex.can_dispatch():
        return response
    ex.broadened = True
    broader = ex.dispatch(
        ToolName.hybrid_retrieve, "b1", hybrid_retrieve.broaden(args, ex.state.filters), step.step_id,
        partial=_retrieval_partial,
    )
    ex.warn(WarningCode.EVIDENCE_BROADENED, "Retrieval filters were broadened to find evidence.")
    if broader.error is None and isinstance(broader.data, RetrievalResult) and broader.data.items:
        return broader
    if response.error is not None and broader.error is not None:
        ex.fail(response.error.code, response.error.message, retryable=response.error.retryable)
        return broader
    return response


def _beyond_service_broadening(args: RetrievalRequest, visitor: QueryFilters) -> bool:
    """Whether ``b1`` would drop a filter the service's own broadening kept (never a visitor's)."""
    filters = args.filters
    planner_years = set(filters.fiscal_years or ()) - set(visitor.fiscal_years or ())
    return bool(planner_years or filters.accessions or filters.report_period_from or filters.report_period_to)


def _collect(ex: _Run, step: PlanStep, tool: ToolName, data: Any) -> None:
    items = ex.items.setdefault(step.step_id, [])
    if isinstance(data, RetrievalResult):
        ex.run.index_id = data.index_id
        for chunk in data.items:
            items.append(EvidenceItem(label=_PLACEHOLDER, kind=EvidenceKind.chunk, chunk=chunk))
        if not data.sufficiency.sufficient:
            if ErrorCode.RETRIEVAL_INSUFFICIENT not in ex.run.abstain_reasons:
                ex.run.abstain_reasons.append(ErrorCode.RETRIEVAL_INSUFFICIENT)
            for issuer_id, covered in data.sufficiency.per_issuer.items():
                if not covered:
                    ex.warn(
                        WarningCode.NOT_INDEXED,
                        "No sufficient indexed evidence was found for this issuer.",
                        issuer_id,
                    )
        if not data.items and ErrorCode.RETRIEVAL_EMPTY not in ex.run.abstain_reasons:
            ex.run.abstain_reasons.append(ErrorCode.RETRIEVAL_EMPTY)
    elif isinstance(data, CalculationResult):
        _add_calculation(ex, items, data)
    elif isinstance(data, ComparisonResult):
        for cell in data.cells:
            _add_calculation(ex, items, cell)
        for warning in data.non_comparability:
            if warning not in ex.warnings:
                ex.warnings.append(warning)
    elif isinstance(data, FactSelection):
        if data.selected is not None:
            items.append(EvidenceItem(label=_PLACEHOLDER, kind=EvidenceKind.fact, fact=data.selected))
        else:
            ex.warn(WarningCode.FACTS_MISSING, "No reported fact matched the requested period.")
            ex.run.abstain_reasons.append(ErrorCode.FACTS_NOT_AVAILABLE)
    elif isinstance(data, CatalogueLookupResult):
        remember_entries(ex.run, data.entries)
        for entry in data.entries[: ex.services.config.max_catalogue_evidence]:
            items.append(EvidenceItem(label=_PLACEHOLDER, kind=EvidenceKind.catalogue, catalogue=entry))
    elif isinstance(data, FilingLookupResult):
        ex.filings[step.step_id] = list(data.filings)


def _add_calculation(ex: _Run, items: list[EvidenceItem], calc: CalculationResult) -> None:
    ex.calculations.append(calc)
    items.append(EvidenceItem(label=_PLACEHOLDER, kind=EvidenceKind.calculation, calculation=calc))
    if calc.value is None:
        for code in calc.reasons or [ErrorCode.CALC_MISSING_INPUT]:
            if code not in ex.run.abstain_reasons:
                ex.run.abstain_reasons.append(code)


def _labelled(
    ex: _Run, plan_steps: list[PlanStep]
) -> tuple[list[EvidenceItem], dict[str, list[str]]]:
    ordered: list[EvidenceItem] = []
    owners: dict[str, list[str]] = {}
    for step in plan_steps:
        for item in ex.items.get(step.step_id, []):
            label = f"E{len(ordered) + 1}"
            ordered.append(item.model_copy(update={"label": label}))
            owners.setdefault(step.step_id, []).append(label)
    return ordered, owners


def executor(state: AgentState, services: AgentServices, run: RunContext) -> dict[str, Any]:
    plan = state.plan
    assert plan is not None
    run.progress.emit(ProgressStage.retrieving_evidence, "started")
    ex = _Run(state, services, run)
    by_cik = {ref.cik: ref for ref in state.scope}
    if plan.intent is Intent.catalogue_question:
        for mention in run.mentions:
            by_cik.setdefault(mention.issuer.cik, mention.issuer)
    readiness = {issuer_id: entry.research_readiness for issuer_id, entry in run.entries.items()}
    scope = ToolScope(
        by_cik=by_cik,
        readiness=readiness,
        filters=state.filters,
        intent=plan.intent,
        dependency_filings=ex.filings,
    )
    for step in topological(list(plan.steps)):
        _execute_step(ex, step, scope)

    for ref in state.scope:
        entry = run.entries.get(ref.issuer_id)
        if entry is not None and entry.is_stale:
            ex.warn(WarningCode.STALE_AVAILABILITY, availability_check_text(entry), ref.issuer_id)

    labelled, owners = _labelled(ex, list(plan.steps))
    sanitized = services.sanitizer.sanitize(labelled)
    if [item.label for item in sanitized] != [item.label for item in labelled]:
        sanitized = [item for item in labelled if item.kind is not EvidenceKind.chunk]  # fail closed
    run.raw_evidence = {item.label: item for item in labelled}
    records: list[ToolCallRecord] = []
    for record, owner in ex.records:
        labels = owners.get(owner or "", []) if record.status in ("ok", "partial") else []
        produced = f"{labels[0]}-{labels[-1]}" if len(labels) > 1 else (labels[0] if labels else None)
        records.append(record.model_copy(update={"result_ref": produced}))

    usable = [
        item
        for item in sanitized
        if not (item.chunk is not None and item.chunk.injection_risk == "high")
    ]
    result: dict[str, Any] = {
        "tool_calls": [*state.tool_calls, *records],
        "tool_calls_used": ex.used,
        "evidence": sanitized,
        "calculations": ex.calculations,
        "warnings": ex.warnings,
        "errors": ex.errors,
    }
    retrieval_failed = any(
        record.status in ("error", "timeout") and record.tool is not ToolName.validate_citations
        for record, _owner in ex.records
    )
    run.progress.emit(
        ProgressStage.retrieving_evidence,
        "failed" if retrieval_failed and not sanitized else "completed",
        f"{len(sanitized)} evidence items",
    )
    if ex.calc_started:
        run.progress.emit(
            ProgressStage.calculating, "completed", f"{len(ex.calculations)} calculations"
        )
    else:
        run.progress.emit(ProgressStage.calculating, "skipped")

    if plan.intent is Intent.help:
        terminal(run, "help")
        result["status"] = RunStatus.completed
        return result
    if not usable and not ex.calculations and not sanitized:
        terminal(run, "abstain_no_evidence")
        if not run.abstain_reasons:
            run.abstain_reasons.append(ErrorCode.RETRIEVAL_EMPTY)
        result["status"] = RunStatus.abstained
    elif not usable and not ex.calculations and not question_is_about_embedded_text(state.user_text):
        terminal(run, "abstain_no_evidence")
        run.abstain_reasons.append(ErrorCode.RETRIEVAL_INSUFFICIENT)
        result["status"] = RunStatus.abstained
    return result


__all__ = ["executor", "topological"]
