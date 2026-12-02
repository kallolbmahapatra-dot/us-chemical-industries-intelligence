"""``synthesizer`` (I §4.5, §6, §7, §10; H §7): a ``DraftAnswer`` from the evidence pack.

Prompt = ``system/base`` (canary rendered) + the strategy prompt (``synthesis/P1|P2|P3``) or, when
the critic asked for a repair, ``synthesis/repair`` with the critic's repair list. The evidence
pack respects the H §7 budget; high-risk chunks are excluded (K §5.2). P2 JSON is rendered into
the same Markdown form, with one format repair if it is malformed. Reasoning blocks were already
stripped by the gateway. Outcomes: draft → ``critic``; no time → ``timed_out``; quota or token
budget → ``budget_exhausted``; malformed or empty output → ``abstained`` (I §5).
"""

from __future__ import annotations

from typing import Any

from cii.agents.drafts import P2FormatError, make_draft, rebuild_text, render_p2
from cii.agents.evidence import pack
from cii.agents.json_extract import JsonExtractionError, extract_json_object
from cii.agents.llm import LlmOutcome, estimate_tokens
from cii.agents.nodes.common import (
    AgentServices,
    add_error,
    escape_untrusted,
    issuer_names,
    terminal,
)
from cii.agents.runtime import RunContext
from cii.contracts.agent import AgentState
from cii.contracts.app_views import ProgressStage
from cii.contracts.enums import (
    CriticVerdict,
    ErrorCode,
    EvidenceKind,
    Intent,
    ModelCallPurpose,
    PromptStrategy,
    RunStatus,
)
from cii.contracts.model_gateway import ChatMessage

P2_FORMAT = (
    'Output: only this JSON object, no other text: {"summary": "<sentence with labels>", '
    '"claims": [{"text": "<sentence without labels>", "evidence": ["E1"]}], "limitations": []}'
)
MARKDOWN_FORMAT = (
    "Output: the corrected answer as plain sentences, each ending with its label(s); "
    'interpretation after a line "Interpretation:"; missing points after "Limitations:".'
)


def _stop(
    state: AgentState, services: AgentServices, run: RunContext, status: RunStatus,
    code: ErrorCode, template: str, message: str,
) -> dict[str, Any]:
    terminal(run, template)
    run.node.error_code = code
    if code not in run.abstain_reasons and status is RunStatus.abstained:
        run.abstain_reasons.append(code)
    run.progress.emit(ProgressStage.writing, "failed", "no draft produced")
    return {"status": status, "errors": add_error(state, services, "synthesizer", code, message)}


def _terminal_from(
    state: AgentState, services: AgentServices, run: RunContext, outcome: LlmOutcome
) -> dict[str, Any]:
    if outcome.terminal == "timed_out" or outcome.error_code is ErrorCode.LLM_TIMEOUT:
        return _stop(
            state, services, run, RunStatus.timed_out, ErrorCode.GRAPH_DEADLINE_EXCEEDED,
            "timed_out", "Synthesis did not finish in time.",
        )
    if outcome.terminal == "budget_exhausted":
        quota = outcome.error_code is ErrorCode.LLM_QUOTA_EXCEEDED
        return _stop(
            state, services, run, RunStatus.budget_exhausted,
            outcome.error_code or ErrorCode.TOKEN_BUDGET_EXCEEDED,
            "quota_exceeded" if quota else "budget_exhausted", "Synthesis exceeded the budget.",
        )
    return _stop(
        state, services, run, RunStatus.abstained, outcome.error_code or ErrorCode.TOOL_FAILED,
        "abstain_no_evidence", "Synthesis failed.",
    )


def synthesizer(state: AgentState, services: AgentServices, run: RunContext) -> dict[str, Any]:
    run.progress.emit(ProgressStage.writing, "started")
    repairing = (
        state.critic is not None
        and state.critic.verdict is CriticVerdict.repair
        and state.draft is not None
    )
    purpose = ModelCallPurpose.synthesis_repair if repairing else ModelCallPurpose.synthesis
    if not services.llm.has_time(run, purpose):
        return _stop(
            state, services, run, RunStatus.timed_out, ErrorCode.GRAPH_DEADLINE_EXCEEDED,
            "timed_out", "Not enough time left for synthesis.",
        )
    strategy = state.prompt_strategy
    system = services.prompts.get("system.base")
    template = services.prompts.get("synthesis.repair" if repairing else f"synthesis.{strategy.value}")
    run.prompt_versions["system"] = system.ref
    run.prompt_versions["synthesis_repair" if repairing else "synthesis"] = template.ref
    system_text = system.render(canary_token=services.config.canary_token)
    question = escape_untrusted(run.redacted_text)
    repair_lines = (
        "\n".join(f"- {line}" for line in state.critic.repair_instructions)
        if repairing and state.critic is not None
        else ""
    )
    fixed = estimate_tokens(system_text) + estimate_tokens(template.body) + estimate_tokens(question)
    fixed += estimate_tokens(repair_lines)
    if repairing and state.draft is not None:
        fixed += estimate_tokens(state.draft.text)
    result = pack(
        list(state.evidence),
        question=run.redacted_text,
        budget_total=services.context_tokens,
        reserve_output=int(services.config.max_output_tokens[purpose]),
        fixed_tokens=fixed,
        issuer_names=issuer_names(state, run),
        industry=state.plan is not None and state.plan.intent is Intent.industry_research,
    )
    run.packed_labels = result.packed
    run.excluded_labels = result.excluded
    if not result.packed:
        return _stop(
            state, services, run, RunStatus.abstained, ErrorCode.RETRIEVAL_INSUFFICIENT,
            "abstain_no_evidence", "No evidence fits the prompt budget.",
        )
    warnings_text = "\n".join(
        f"Data warning: {warning.code.value} - {warning.message}" for warning in state.warnings
    ) or "(no data warnings)"
    if repairing and state.draft is not None:
        draft_text = rebuild_text(list(state.draft.sentences), run.sentence_parts)
        user = template.render(
            question=question,
            evidence=result.evidence_text,
            calculations=result.calculation_text,
            draft=escape_untrusted(draft_text),
            violations=repair_lines or "- none",
            output_format=P2_FORMAT if strategy is PromptStrategy.P2 else MARKDOWN_FORMAT,
        )
    else:
        user = template.render(
            question=question,
            evidence=result.evidence_text,
            calculations=result.calculation_text,
            warnings=warnings_text,
        )
    messages = [ChatMessage(role="system", content=system_text), ChatMessage(role="user", content=user)]
    is_p2 = strategy is PromptStrategy.P2
    outcome = services.llm.call(run, purpose, messages, json_mode=is_p2)
    if outcome.text is None:
        return _terminal_from(state, services, run, outcome)
    text = outcome.text
    if is_p2:
        rendered, problem = _p2(text)
        if rendered is None:
            fix = messages + [
                ChatMessage(role="assistant", content="(output rejected)"),
                ChatMessage(
                    role="user",
                    content=f"The output was not valid: {problem}. {P2_FORMAT}",
                ),
            ]
            repaired = services.llm.call(run, ModelCallPurpose.synthesis_repair, fix, json_mode=True)
            if repaired.text is None:
                return _terminal_from(state, services, run, repaired)
            rendered, problem = _p2(repaired.text)
            if rendered is None:
                return _stop(
                    state, services, run, RunStatus.abstained, ErrorCode.LLM_MALFORMED_JSON,
                    "abstain_unsupported", "Synthesis output was malformed after one repair.",
                )
        text = rendered

    calc_labels = {
        item.label for item in state.evidence if item.kind is EvidenceKind.calculation
    }
    draft, parts = make_draft(strategy, text, lambda label: label in calc_labels)
    # A calculation-only question whose draft has no sentence (live-style: the model wrote only
    # "Limitations: ...") goes on to the critic, which answers it from the engine's results
    # (``critic._engine_only_answer``); local acceptance 2026-12-02, "What was Celanese's cash conversion
    # for fiscal 2025?", abstained here although the engine had explained why the ratio is not meaningful.
    calculation_only = (
        state.plan is not None
        and bool(state.plan.steps)
        and all(step.tool in ("calculate_metric", "compare_metrics") for step in state.plan.steps)
    )
    if not draft.sentences and not (calculation_only and calc_labels):
        return _stop(
            state, services, run, RunStatus.abstained, ErrorCode.CITATION_MISSING,
            "abstain_no_evidence", "The draft contained no answer sentences.",
        )
    run.sentence_parts = parts
    run.progress.emit(ProgressStage.writing, "completed", f"{len(draft.sentences)} sentences")
    return {"draft": draft, "repairs": state.repairs + 1 if repairing else state.repairs}


def _p2(text: str) -> tuple[str | None, str]:
    try:
        return render_p2(extract_json_object(text)), ""
    except JsonExtractionError as exc:
        return None, str(exc)
    except P2FormatError as exc:
        return None, str(exc)


__all__ = ["synthesizer"]
