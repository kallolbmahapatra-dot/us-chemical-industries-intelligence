"""``policy_gate`` (I §4.1, §5; K §5.1, §6): the ``ScopePolicy`` decision.

The policy sees the research-ready part of the selection (``indexed`` or ``facts_only``) as its
scope, so "issuer-specific question without a research-ready issuer" becomes ``clarify``. The
policy's ``template_key`` selects the refusal / clarification text, or a policy note shown with an
allowed answer (partial injection, legal attribution). A policy failure refuses nothing silently:
it ends the run as ``failed``.
"""

from __future__ import annotations

from typing import Any

from cii.agents.nodes.common import RESEARCH_READY, AgentServices, research_ready_refs, terminal
from cii.agents.runtime import RunContext
from cii.contracts.agent import AgentState, PolicyContext
from cii.contracts.app_views import ProgressStage
from cii.contracts.enums import PolicyDecision, RunStatus
from cii.contracts.errors import CIIError
from cii.contracts.issuer import RegistrantMention
from cii.contracts.warning_texts import AVAILABILITY_REASON_TEXTS

_MESSAGE_MAX = 300  # ErrorPayload.user_message
_READINESS_TEXT = {
    "metadata_only": "only its catalogue record is loaded, no filings or financial data",
    "facts_only": "its financial data is loaded but its filings are not",
    "not_ready": "its filings and financial data are not loaded",
}


def _named(mentions: list[RegistrantMention]) -> str:
    names: list[str] = []
    for mention in mentions:
        label = f"{mention.name} ({mention.tickers[0]})" if mention.tickers else mention.name
        if label not in names:
            names.append(label)
    if len(names) > 2:
        names = [*names[:2], "others"]
    return " and ".join(names)


def outside_scope_message(mentions: list[RegistrantMention], *, note: bool) -> str:
    """Deterministic text naming the SEC registrants outside CII's scope (never model text)."""
    names = _named(mentions)
    verb = "is" if len({m.cik for m in mentions}) == 1 else "are"
    if note:
        text = (
            f"{names} {verb} outside CII's research scope (US chemical-industry issuers); this answer covers "
            "only the chemical-industry companies named."
        )
    else:
        pronoun = "it" if verb == "is" else "them"
        text = (
            f"{names} {verb} outside CII's research scope. CII researches US chemical-industry companies from "
            f"their SEC filings and holds no filings or financial data for {pronoun}, so it did not answer."
        )
    return text if len(text) <= _MESSAGE_MAX else text[: _MESSAGE_MAX - 1] + "…"


def _not_ready_message(services: AgentServices, run: RunContext) -> str | None:
    """A named catalogued issuer that is not research-ready, said by name (else ``None``)."""
    for mention in run.mentions:
        try:
            entry = services.tools.catalogue.get_entry(mention.issuer.issuer_id)
        except CIIError:
            continue
        reason = _READINESS_TEXT.get(str(entry.research_readiness))
        if entry.research_readiness in RESEARCH_READY and not entry.selectable:
            # Its data is loaded, but it fails the filing-availability rules (live 2026-12-02: Enlightify Inc.,
            # tier C, no 10-K or 10-Q in the last 365 days, was said to lack loaded filings).
            texts = [AVAILABILITY_REASON_TEXTS[r] for r in entry.failure_reasons if r in AVAILABILITY_REASON_TEXTS]
            reason = "it does not meet CII's filing-availability rules" + (
                f" ({texts[0][0].lower()}{texts[0][1:].rstrip('.')})" if texts else ""
            )
        if reason is None:
            continue
        text = (
            f"{entry.issuer.name} is in CII's catalogue of chemical-industry issuers but is not research-ready: "
            f"{reason}, so CII cannot answer about it."
        )
        return text if len(text) <= _MESSAGE_MAX else text[: _MESSAGE_MAX - 1] + "…"
    return None


def policy_gate(state: AgentState, services: AgentServices, run: RunContext) -> dict[str, Any]:
    assert state.input_check is not None
    context = PolicyContext(
        input_check=state.input_check,
        scope=research_ready_refs(run),
        mentions=run.mentions,
        external_mentions=run.external_mentions,
    )
    policy = services.scope_policy.decide(state.user_text, context)
    composed: str | None = None
    if policy.template_key in ("issuer_outside_scope", "policy_note_outside_scope") and run.external_mentions:
        composed = outside_scope_message(run.external_mentions, note=policy.template_key.startswith("policy_note"))
    elif (
        policy.template_key == "clarify_scope"
        and "clarify.mention_outside_scope" in policy.rule_ids
        and not run.selected_entries
    ):
        composed = _not_ready_message(services, run)
    if composed is not None and policy.template_key is not None:
        run.policy_messages[policy.template_key] = composed
        policy = policy.model_copy(update={"user_message": composed})
    if policy.template_key is not None and policy.user_message is None:
        message = services.templates.get(policy.template_key).message
        policy = policy.model_copy(update={"user_message": message})
    result: dict[str, Any] = {"policy": policy}
    if policy.decision is PolicyDecision.allow:
        if policy.template_key is not None:
            run.policy_notes.append(policy.template_key)
        run.progress.emit(ProgressStage.checking_scope, "completed", "in scope")
        return result
    assert policy.template_key is not None
    terminal(run, policy.template_key)
    if policy.decision is PolicyDecision.clarify:
        result["status"] = RunStatus.needs_clarification
        run.progress.emit(ProgressStage.checking_scope, "completed", "clarification needed")
    else:
        result["status"] = RunStatus.refused
        run.progress.emit(ProgressStage.checking_scope, "completed", "refused by policy")
    return result


__all__ = ["policy_gate"]
