"""Conversation context: what a follow-up question inherits from the question it follows.

A visitor asks "What was Dow's latest annual revenue?", then "What was its operating income for the
same year?", then "Compare that with Eastman Chemical.". Each question is a run of its own; the
second and third only make sense with the first. Live acceptance 2026-12-02 (no context): "its
operating income" was answered with another company's figure, and "Compare that with Eastman"
covered Eastman alone.

``load_context`` reads the run a question follows up (``ResearchRequest.follow_up_of``) from the
query-run store, only when it belongs to the same visitor session (a run of another session reads as
no context at all, exactly like a run that does not exist), and keeps what the next question may
inherit:

* ``targets``: the issuers the previous answer was about (its plan's target CIKs; never the
  industry-wide scope of an industry question, which is not "the company" of a follow-up);
* ``metric_ids`` and ``period``: the metrics its plan calculated and the period it asked for;
* ``question``: its redacted text (shown to the model planner as context, never stored again).

How a follow-up uses it is decided where the question is read: ``ingress`` (which companies),
``cii.agents.planning`` (which metrics and period). Nothing is inherited when the visitor selected
companies explicitly or named the companies of an industry-wide question.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from cii.agents.models import QueryRunRecord
from cii.agents.repo import QueryRunRepository
from cii.catalogue.api import CatalogueQuery
from cii.contracts.agent import SELECTION_MAX_ISSUERS, Plan
from cii.contracts.enums import Intent
from cii.contracts.errors import CIIError
from cii.contracts.facts import PeriodSpec
from cii.contracts.ids import issuer_id_for
from cii.contracts.issuer import CatalogueEntry, IssuerRef

_log = logging.getLogger(__name__)

_CALC_TOOLS = ("calculate_metric", "compare_metrics")


@dataclass(frozen=True, slots=True)
class ConversationContext:
    previous_query_run_id: UUID
    question: str
    targets: tuple[IssuerRef, ...]
    metric_ids: tuple[str, ...]
    period: PeriodSpec | None
    intent: Intent | None
    # the companies of this session's answer before the previous one ("What was Linde's net income?" ->
    # "What about Air Products?" -> "Compare their operating margins.": Linde, then Air Products)
    earlier_targets: tuple[IssuerRef, ...] = ()


def _plan_metrics(plan: Plan) -> tuple[str, ...]:
    found: list[str] = []
    for step in plan.steps:
        if step.tool not in _CALC_TOOLS:
            continue
        single = step.args.get("metric_id")
        many = step.args.get("metric_ids")
        for metric in ([single] if isinstance(single, str) else []) + (
            [str(m) for m in many] if isinstance(many, list) else []
        ):
            if metric not in found:
                found.append(metric)
    return tuple(found)


def _plan_period(plan: Plan) -> PeriodSpec | None:
    for step in plan.steps:
        if step.tool in _CALC_TOOLS and isinstance(step.args.get("period"), dict):
            try:
                return PeriodSpec.model_validate(step.args["period"])
            except ValueError:
                return None
    return None


def load_context(
    repo: QueryRunRepository,
    catalogue: CatalogueQuery,
    *,
    session_id: UUID | None,
    follow_up_of: UUID | None,
) -> ConversationContext | None:
    """The context of the run ``follow_up_of`` of this session, or ``None``."""
    if follow_up_of is None or session_id is None:
        return None
    try:
        previous = repo.get(follow_up_of)
    except CIIError:
        _log.warning("conversation context not readable")
        return None
    if previous is None or previous.session_id != session_id or previous.status == "running":
        return None
    plan = previous.plan
    targets = _targets_of(previous, catalogue)
    earlier: list[IssuerRef] = []
    try:
        for run in repo.list_for_session(session_id, limit=_EARLIER_LOOKBACK):
            if run.created_at < previous.created_at and run.status != "running":
                earlier = _targets_of(run, catalogue)
                break
    except CIIError:
        earlier = []
    return ConversationContext(
        previous_query_run_id=previous.query_run_id,
        question=(previous.query_text_redacted or "")[:300],
        targets=tuple(targets),
        metric_ids=_plan_metrics(plan) if plan is not None else (),
        period=_plan_period(plan) if plan is not None else None,
        intent=plan.intent if plan is not None else None,
        earlier_targets=tuple(earlier),
    )


def _targets_of(run: QueryRunRecord, catalogue: CatalogueQuery) -> list[IssuerRef]:
    """The issuers a run's answer was about: its plan's target CIKs (never the industry-wide scope)."""
    plan = run.plan
    # the run's own scope holds the issuers it used; its plan names the CIKs the answer was about
    in_scope: dict[str, IssuerRef] = {}
    for issuer_id in run.scope_issuer_ids:
        try:
            entry = catalogue.get_entry(issuer_id)
        except CIIError:
            continue
        if entry is not None:
            in_scope.setdefault(entry.issuer.cik, entry.issuer)
    targets: list[IssuerRef] = []
    if plan is not None and plan.intent is not Intent.industry_research:
        for cik in plan.target_ciks[:SELECTION_MAX_ISSUERS]:
            ref = in_scope.get(cik)
            if ref is None:
                found: CatalogueEntry | None
                try:
                    found = catalogue.get_entry(issuer_id_for(cik))
                except (CIIError, ValueError):
                    found = None
                ref = found.issuer if found is not None else None
            if ref is not None:
                targets.append(ref)
    elif plan is None and len(in_scope) <= SELECTION_MAX_ISSUERS:
        targets = list(in_scope.values())
    return targets


_EARLIER_LOOKBACK = 10  # runs of the session read to find the answer before the previous one
# A follow-up comparing the companies of the conversation without naming them ("Compare their operating
# margins." after "What about Air Products?"; live 2026-12-02 it covered Air Products alone) ...
_COMPARES_COMPANIES = re.compile(
    r"\b(?:compare[sd]?|comparison|comparing|versus|vs\.?|both|the\s+two|which\s+of|between)\b", re.IGNORECASE
)
# ... unless it compares periods of one company ("Compare it with last year").
_COMPARES_PERIODS = re.compile(
    r"\b(?:years?|quarters?|periods?|prior|previous|last|trend|over\s+time|fy\s?\d{2,4}|q[1-4])\b", re.IGNORECASE
)
# A follow-up that adds companies to the previous ones ("Compare that with Eastman Chemical").
_ADDS_TO_PREVIOUS = re.compile(
    r"\b(?:compare[sd]?|comparison|comparing|versus|vs\.?|relative\s+to|against|both|"
    r"(?:better|worse|higher|lower|bigger|smaller|stronger|weaker)\s+than)\b",
    re.IGNORECASE,
)
# A question about the industry rather than the companies of the conversation.
_INDUSTRY_WIDE = re.compile(
    r"\b(?:industry|sector|peers|other\s+(?:companies|issuers|producers)|"
    r"chemical\s+(?:companies|issuers|producers)|all\s+(?:companies|issuers)|across\s+(?:the\s+)?"
    r"(?:companies|issuers|industry))\b",
    re.IGNORECASE,
)


def inherited_targets(
    question: str, context: ConversationContext | None, named: Sequence[IssuerRef]
) -> list[IssuerRef]:
    """The issuers a follow-up is about when the visitor selected none (empty: inherit nothing).

    * names no company and is not industry-wide: the previous answer's companies, preceded by those of the
      answer before it when it compares companies and the previous answer was about one company that the
      visitor had just switched to ("What about Air Products?" -> "Compare their operating margins.");
    * names companies and compares them with the previous ones: the previous companies, then the
      named ones (at most five);
    * otherwise: nothing is inherited (the named companies alone are the scope).
    """
    if context is None or not context.targets:
        return []
    if not named:
        if _INDUSTRY_WIDE.search(question):
            return []
        if (
            len(context.targets) == 1
            and context.earlier_targets
            and _COMPARES_COMPANIES.search(question)
            and not _COMPARES_PERIODS.search(question)
        ):
            merged: dict[UUID, IssuerRef] = {}
            for ref in [*context.earlier_targets, *context.targets]:
                merged.setdefault(ref.issuer_id, ref)
            if len(merged) > 1:
                return list(merged.values())[:SELECTION_MAX_ISSUERS]
        return list(context.targets)
    if not _ADDS_TO_PREVIOUS.search(question):
        return []
    merged = {}
    for ref in [*context.targets, *named]:
        merged.setdefault(ref.issuer_id, ref)
    return list(merged.values())[:SELECTION_MAX_ISSUERS]


def planner_question(question: str, context: ConversationContext | None) -> str:
    """The question as the model planner sees it: with the previous question when it is a follow-up."""
    if context is None or not context.question:
        return question
    return f"{question}\n(This follows up the previous question: {context.question})"


__all__ = [
    "ConversationContext",
    "inherited_targets",
    "load_context",
    "planner_question",
]
