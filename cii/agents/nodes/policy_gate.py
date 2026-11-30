"""``policy_gate`` (I §4.1, §5; K §5.1, §6): the ``ScopePolicy`` decision.

The policy sees the research-ready part of the selection (``indexed`` or ``facts_only``) as its
scope, so "issuer-specific question without a research-ready issuer" becomes ``clarify``. The
policy's ``template_key`` selects the refusal / clarification text, or a policy note shown with an
allowed answer (partial injection, legal attribution). A policy failure refuses nothing silently:
it ends the run as ``failed``.
"""

from __future__ import annotations

from typing import Any

from cii.agents.nodes.common import AgentServices, research_ready_refs, terminal
from cii.agents.runtime import RunContext
from cii.contracts.agent import AgentState, PolicyContext
from cii.contracts.app_views import ProgressStage
from cii.contracts.enums import PolicyDecision, RunStatus


def policy_gate(state: AgentState, services: AgentServices, run: RunContext) -> dict[str, Any]:
    assert state.input_check is not None
    context = PolicyContext(
        input_check=state.input_check,
        scope=research_ready_refs(run),
        mentions=run.mentions,
    )
    policy = services.scope_policy.decide(state.user_text, context)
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
