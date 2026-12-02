"""``planner`` (I §4.3, §6, §8): a validated ``plan.v1`` from the fast path, the model or fallback.

Order: deterministic fast path (no model call) → LLM planner (JSON mode only if the capability
says so) → strict extraction + Pydantic + semantic validation → one repair call with the
validation messages → deterministic fallback plan. ``plan_source`` records which one produced the
plan. A deadline or token budget that does not allow the planner call ends the run as
``timed_out`` / ``budget_exhausted`` (I §5); quota exhaustion ends it as ``budget_exhausted``.

Industry research: the scope becomes ``CatalogueQuery.research_ready_scope(selection, limit=12)``
(ADR-0017 D-04 ordering, D-37 cap) once the plan's intent is known (I §4.2). When the catalogue has
more research-ready issuers than the cap, the issuers whose indexed filings match the question best
(``cii.agents.industry_scope``) come after the visitor's selection and before the recency fill.
Positions are counted in distinct companies: issuers that are one company (co-registrants of one
10-K, an approved relationship, a confirmed same-company record) are grouped before the cap applies.
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from cii.agents.conversation import planner_question
from cii.agents.industry_scope import rank_by_relevance
from cii.agents.nodes.common import (
    AgentServices,
    add_error,
    escape_untrusted,
    remember_entries,
    research_ready_refs,
    terminal,
)
from cii.agents.planning import (
    INDUSTRY,
    PlanningInputs,
    fallback_plan,
    fast_path,
    parse_plan,
    validate_plan,
)
from cii.agents.runtime import RunContext
from cii.contracts.agent import INDUSTRY_SCOPE_MAX_ISSUERS, AgentState, Plan
from cii.contracts.app_views import ProgressStage
from cii.contracts.enums import (
    ErrorCode,
    Intent,
    ModelCallPurpose,
    PeriodBasis,
    PlanSource,
    RunStatus,
)
from cii.contracts.errors import CIIError
from cii.contracts.issuer import CatalogueEntry, IssuerRef
from cii.contracts.model_gateway import ChatMessage


def _relevant_issuers(services: AgentServices, run: RunContext, selected: list[UUID]) -> list[UUID]:
    """The best-matching research-ready issuers for this question, when not all of them fit.

    Positions are counted in distinct companies (``research_ready_companies``): a company already
    selected takes no further position, and one company never takes two.
    """
    try:
        ready = services.tools.catalogue.research_ready_entries()
        companies = services.tools.catalogue.research_ready_companies()
    except CIIError:
        return []

    def company(issuer_id: UUID) -> UUID:
        return companies.get(issuer_id, issuer_id)

    selected_companies = {company(issuer_id) for issuer_id in selected}
    free = INDUSTRY_SCOPE_MAX_ISSUERS - len(selected_companies)
    if free < 1:
        return []
    candidates = [
        entry.issuer.issuer_id
        for entry in ready
        if entry.research_readiness == "indexed"
        and company(entry.issuer.issuer_id) not in selected_companies
    ]
    if len({company(issuer_id) for issuer_id in candidates}) <= free:
        return []  # every company fits: the D-04 order alone decides
    return rank_by_relevance(
        services.tools.retriever,
        run.redacted_text,
        candidates,
        run.request.filters,
        limit=free,
        company_of=companies,
    )


def _industry_entries(services: AgentServices, run: RunContext) -> list[CatalogueEntry]:
    selected = [entry.issuer.issuer_id for entry in run.selected_entries]
    preferred = [*selected, *_relevant_issuers(services, run, selected)]
    try:
        entries = services.tools.catalogue.research_ready_scope(
            preferred, limit=INDUSTRY_SCOPE_MAX_ISSUERS
        )
    except CIIError:
        return []
    return list(entries)[:INDUSTRY_SCOPE_MAX_ISSUERS]


def _scope_lines(entries: list[CatalogueEntry], label: str) -> list[str]:
    return [
        f"- {entry.issuer.name} | CIK {entry.issuer.cik} | tickers "
        f"{', '.join(entry.tickers) or 'none'} | readiness {entry.research_readiness}{label}"
        for entry in entries
    ]


_log = logging.getLogger(__name__)


class _Fallback:
    """Why the model's plan was not used (recorded on the planner step and logged; never user text).

    The live evaluation of 2026-11-29 had 14 fallback plans in 45 planned runs and nothing recorded
    why, so the rate could not be attributed to the model, the prompt or the validator.
    """

    def __init__(self) -> None:
        self.reason: str | None = None
        self.errors: list[str] = []

    def set(self, reason: str, errors: list[str] | None = None) -> None:
        self.reason = reason
        self.errors = [error[:160] for error in (errors or [])[:8]]


def _llm_plan(
    services: AgentServices,
    run: RunContext,
    inputs: PlanningInputs,
    scope_text: str,
    metrics_text: str,
    validate: Any,
    why: _Fallback | None = None,
) -> tuple[Plan | None, PlanSource | None, str | None]:
    """``(plan, source, terminal_status)``; ``(None, None, None)`` means: use the fallback, and
    ``why`` (if given) then says why: ``llm_unavailable``, ``plan_invalid`` (parse or validation
    messages kept), ``repair_skipped`` (no time left) or ``repair_invalid``."""
    why = why or _Fallback()
    system = services.prompts.get("system.base")
    planner = services.prompts.get("planner.planner")
    run.prompt_versions["system"] = system.ref
    run.prompt_versions["planner"] = planner.ref
    question = escape_untrusted(planner_question(run.redacted_text, run.conversation))
    system_text = system.render(canary_token=services.config.canary_token)
    messages = [
        ChatMessage(role="system", content=system_text),
        ChatMessage(
            role="user",
            content=planner.render(question=question, scope=scope_text, metrics=metrics_text),
        ),
    ]
    outcome = services.llm.call(run, ModelCallPurpose.planner, messages, json_mode=True)
    if outcome.terminal is not None:
        return None, None, outcome.terminal
    if outcome.text is None:
        why.set("llm_unavailable", [outcome.error_code.value] if outcome.error_code else [])
        return None, None, None
    plan, errors = parse_plan(outcome.text)
    if plan is not None:
        errors = validate(plan)
        if not errors:
            return plan, PlanSource.llm, None
    why.set("plan_invalid", errors)
    repair = services.prompts.get("planner.planner_repair")
    run.prompt_versions["planner_repair"] = repair.ref
    if not services.llm.has_time(run, ModelCallPurpose.planner_repair):
        why.set("repair_skipped", errors)
        return None, None, None
    messages = [
        ChatMessage(role="system", content=system_text),
        ChatMessage(
            role="user",
            content=repair.render(
                question=question,
                scope=scope_text,
                metrics=metrics_text,
                errors="\n".join(f"- {error}" for error in errors[:8]),
            ),
        ),
    ]
    outcome = services.llm.call(run, ModelCallPurpose.planner_repair, messages, json_mode=True)
    if outcome.terminal == "budget_exhausted" and outcome.error_code is ErrorCode.LLM_QUOTA_EXCEEDED:
        return None, None, outcome.terminal
    if outcome.text is None:
        why.set("repair_unavailable", errors)
        return None, None, None
    plan, repair_errors = parse_plan(outcome.text)
    if plan is not None:
        repair_errors = validate(plan)
        if not repair_errors:
            return plan, PlanSource.llm_repaired, None
    why.set("repair_invalid", [*errors[:4], *(f"repair: {e}" for e in repair_errors[:4])])
    return None, None, None


def planner(state: AgentState, services: AgentServices, run: RunContext) -> dict[str, Any]:
    run.progress.emit(ProgressStage.planning, "started")
    metrics = []
    try:
        metrics = services.tools.metrics.list()
    except CIIError:
        metrics = []
    metric_ids = {metric.id for metric in metrics}
    run.metric_names = {metric.id: metric.name for metric in metrics}
    metric_basis: dict[str, PeriodBasis] = {metric.id: metric.basis for metric in metrics}
    keyword_map = {
        metric: list(words) for metric, words in services.keyword_map.items() if metric in metric_ids
    }
    selection = research_ready_refs(run)
    context = run.conversation
    inputs = PlanningInputs(
        question=state.user_text,
        query_text=run.redacted_text[:300],
        scope=selection,
        # an inherited scope is the question's own: "Compare that with Eastman" is about Dow and
        # Eastman although it names only Eastman
        mentions=[] if run.scope_inherited else [mention.issuer for mention in run.mentions],
        metric_basis=metric_basis,
        keyword_map=keyword_map,
        context_metrics=tuple(context.metric_ids) if context is not None else (),
        context_period=context.period if context is not None else None,
    )
    industry_entries: list[CatalogueEntry] | None = None
    if INDUSTRY.search(state.user_text) or not selection:
        industry_entries = _industry_entries(services, run)
        remember_entries(run, industry_entries)
    industry_refs = [entry.issuer for entry in industry_entries or []]
    mention_ciks = {mention.issuer.cik for mention in run.mentions}

    def validate(plan: Plan) -> list[str]:
        allowed = {ref.cik for ref in selection}
        if plan.intent is Intent.industry_research:
            allowed |= {ref.cik for ref in industry_refs}
        if plan.intent is Intent.catalogue_question:
            allowed |= mention_ciks
        return validate_plan(plan, allowed_ciks=allowed, metric_ids=metric_ids)

    plan = fast_path(inputs)
    source: PlanSource | None = PlanSource.deterministic_fast_path if plan is not None else None
    if plan is not None and validate(plan):
        plan, source = None, None
    if plan is None and not selection and industry_entries is not None:
        # An industry-wide question with nothing selected and no company named has one template:
        # a single retrieval over the industry scope (planner prompt, I §4.3). Live 2026-11-30 with
        # 107 research-ready companies: the model's 12-issuer plan exceeded the 400-token planner
        # budget twice (invalid JSON), the run fell back to this same plan after ~36 s and then ran
        # out of time before synthesis. The template is applied directly and recorded as a fast path.
        candidate = fallback_plan(inputs, industry_scope=industry_refs)
        if candidate.intent is Intent.industry_research and candidate.steps and not validate(candidate):
            plan, source = candidate, PlanSource.deterministic_fast_path
    if plan is None:
        scope_entries = [run.entries[ref.issuer_id] for ref in selection if ref.issuer_id in run.entries]
        lines = _scope_lines(scope_entries, "")
        selected_ids = {ref.issuer_id for ref in selection}
        lines += _scope_lines(
            [e for e in industry_entries or [] if e.issuer.issuer_id not in selected_ids],
            " (industry research only)",
        )
        metrics_text = "\n".join(f"- {metric.id}: {metric.name}" for metric in metrics) or "- none"
        why = _Fallback()
        plan, source, terminal_status = _llm_plan(
            services, run, inputs, "\n".join(lines) or "- none", metrics_text, validate, why
        )
        if terminal_status is not None:
            status = RunStatus.timed_out if terminal_status == "timed_out" else RunStatus.budget_exhausted
            code = (
                ErrorCode.GRAPH_DEADLINE_EXCEEDED
                if status is RunStatus.timed_out
                else ErrorCode.TOKEN_BUDGET_EXCEEDED
            )
            terminal(run, "timed_out" if status is RunStatus.timed_out else "budget_exhausted")
            run.node.error_code = code
            run.progress.emit(ProgressStage.planning, "failed", "planning stopped")
            return {
                "status": status,
                "errors": add_error(state, services, "planner", code, "Planning could not run."),
            }
        if plan is None:
            plan = fallback_plan(inputs, industry_scope=industry_refs)
            source = PlanSource.deterministic_fallback
            # Visible on the planner step (query_step.error_code) and in the logs: a fallback is
            # never silent, and its cause can be counted.
            run.node.error_code = (
                ErrorCode.LLM_SCHEMA_INVALID if why.reason in ("plan_invalid", "repair_invalid", "repair_skipped")
                else ErrorCode.PLAN_INVALID
            )
            _log.info(
                "planner_fallback",
                extra={
                    "query_run_id": str(run.query_run_id),
                    "reason": why.reason or "unknown",
                    "validation": why.errors,
                    "fallback_intent": plan.intent.value,
                },
            )
            if validate(plan):  # the fallback is built from the scope; anything else is a defect
                run.node.error_code = ErrorCode.PLAN_INVALID
                plan = Plan(
                    plan_version="plan.v1",
                    intent=plan.intent,
                    target_ciks=[],
                    time_scope=plan.time_scope,
                    steps=[],
                    answer_style=plan.answer_style,
                )
    assert plan is not None and source is not None
    scope: list[IssuerRef] = list(state.scope)
    if plan.intent is Intent.industry_research and industry_refs:
        scope = industry_refs
    run.progress.emit(
        ProgressStage.planning, "completed", f"{len(plan.steps)} steps ({source.value})"
    )
    return {"plan": plan, "plan_source": source, "scope": scope}


__all__ = ["planner"]
