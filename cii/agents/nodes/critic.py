"""``critic`` (I §4.6, §6, §9; H §8.2; K §5.4): deterministic checks of a draft.

All checks always run:

* citation validation V1-V8 through ``validate_citations`` (``CitationBuilder`` +
  ``CitationValidator``, call ``c1`` / ``c2``) against the unsanitized evidence that was packed
  into the prompt (a label the model never saw is unknown);
* ``OutputGuard``: advice language → ``refuse``; canary / secret leakage → ``refuse``; legal
  conclusions outside attributed quotes → repair, then strip; issuers outside the scope → strip;
* periods: every cited calculation's period must be stated → repair once, else appended.

Verdicts: ``repair`` only when ``repairs = 0``, time is left and the violation digest differs from
the previous critic's (loop guard); otherwise offending sentences are stripped and the answer
passes if at least one valid cited factual sentence remains, else ``abstain``. A failure of the
validation tool itself is an internal error → ``abstain``. Stripping keeps the original sentence
indexes, so the citation report stays aligned with the kept sentences.
"""

from __future__ import annotations

from typing import Any

from cii.agents.drafts import rebuild_text
from cii.agents.nodes.common import AgentServices, add_error, terminal
from cii.agents.runtime import RunContext
from cii.agents.tools import validate_citations
from cii.contracts.agent import AgentState, CriticReport, OutputContext, ToolCallRecord
from cii.contracts.app_views import ProgressStage
from cii.contracts.citations import CitationReport, DraftAnswer, DraftSentence
from cii.contracts.enums import (
    CitationValidationStatus,
    CriticVerdict,
    ErrorCode,
    EvidenceKind,
    ModelCallPurpose,
    RunStatus,
    ToolName,
)
from cii.contracts.errors import CIIError
from cii.contracts.ids import canonical_json, sha256_hex
from cii.contracts.tools import CitationValidationArgs

_VALID = (CitationValidationStatus.valid, CitationValidationStatus.weak_support)


def _index(finding: str) -> int | None:
    head, _, tail = finding.rpartition(":")
    try:
        return int(tail) if head else None
    except ValueError:
        return None


def _abstain(
    state: AgentState, services: AgentServices, run: RunContext, code: ErrorCode, message: str,
    report: CriticReport | None = None,
) -> dict[str, Any]:
    terminal(run, "abstain_unsupported")
    run.node.error_code = code
    if code not in run.abstain_reasons:
        run.abstain_reasons.append(code)
    run.progress.emit(ProgressStage.verifying_citations, "failed", "answer could not be verified")
    result: dict[str, Any] = {
        "status": RunStatus.abstained,
        "errors": add_error(state, services, "critic", code, message),
    }
    if report is not None:
        result["critic"] = report
    return result


def critic(state: AgentState, services: AgentServices, run: RunContext) -> dict[str, Any]:
    run.progress.emit(ProgressStage.verifying_citations, "started")
    draft = state.draft
    assert draft is not None
    call_id = "c1" if state.repairs == 0 else "c2"
    packed = [run.raw_evidence[label] for label in run.packed_labels if label in run.raw_evidence]
    calculations = [item.calculation for item in packed if item.calculation is not None]
    scope_ids = [ref.issuer_id for ref in state.scope]
    args = CitationValidationArgs(
        draft=draft, evidence=packed, calculations=calculations, scope_issuer_ids=scope_ids
    )
    response = services.dispatcher.dispatch(
        ToolName.validate_citations,
        call_id,
        float(services.config.tool_timeout_s[ToolName.validate_citations]),
        lambda: validate_citations.run(args, services.tools),
    )
    record = ToolCallRecord(
        call_id=call_id,
        tool=ToolName.validate_citations,
        status="timeout"
        if response.error is not None and response.error.code is ErrorCode.TOOL_TIMEOUT
        else response.status,
        duration_ms=response.duration_ms,
        error_code=response.error.code if response.error is not None else None,
        result_ref=None,
    )
    run.node.tool_calls.append(record)
    tool_calls = [*state.tool_calls, record]
    if response.error is not None or not isinstance(response.data, CitationReport):
        out = _abstain(state, services, run, ErrorCode.TOOL_FAILED, "Citation validation failed.")
        out["tool_calls"] = tool_calls
        return out
    report: CitationReport = response.data
    try:
        guard = services.output_guard.check(draft, OutputContext(scope=list(state.scope)))
    except CIIError:
        out = _abstain(state, services, run, ErrorCode.TOOL_FAILED, "Output checks failed.")
        out["tool_calls"] = tool_calls
        return out

    valid_labels = {c.evidence_label for c in report.citations if c.validation.status in _VALID}
    invalid_labels = set(report.invalid_labels) | {
        c.evidence_label for c in report.citations if c.validation.status not in _VALID
    }
    calc_items = {item.label: item.calculation for item in packed if item.kind is EvidenceKind.calculation}

    violations: list[str] = [code.value for code in report.violations]
    instructions: list[str] = []
    strip: set[int] = set()
    repairable = False
    sentences = list(draft.sentences)
    for sentence in sentences:
        i = sentence.index
        has_valid = any(label in valid_labels for label in sentence.labels)
        if i in report.uncited_sentences or (sentence.labels and not has_valid):
            violations.append(f"uncited:{i}")
            instructions.append(
                f"Sentence {i + 1}: cite a valid evidence label from the list or remove the sentence."
            )
            strip.add(i)
            repairable = True
        for label in sentence.labels:
            if label in invalid_labels:
                violations.append(f"invalid_label:{i}")
                instructions.append(
                    f"Sentence {i + 1}: label [{label[:12]}] is not valid evidence; cite only listed labels."
                )
                repairable = True
        for number in report.unsupported_numbers:
            if number and number in sentence.text:
                violations.append(f"unsupported_number:{i}")
                instructions.append(
                    f"Sentence {i + 1}: the figure {number[:24]} is not in the cited evidence; copy "
                    "the exact figure from the evidence or remove it."
                )
                strip.add(i)
                repairable = True
    for finding in guard.legal_language_findings:
        index = _index(finding)
        violations.append(finding)
        if index is not None and index >= 0:
            instructions.append(
                f"Sentence {index + 1}: do not state a legal or compliance conclusion; attribute "
                "the statement to the issuer (for example: the company states that ...)."
            )
            strip.add(index)
            repairable = True
    for index in guard.out_of_scope_sentences:
        violations.append(f"out_of_scope:{index}")
        instructions.append(f"Sentence {index + 1}: remove issuers outside the selected scope.")
        strip.add(index)
    full_text = " ".join(sentence.text for sentence in sentences)
    missing_periods: dict[str, str] = {}
    for label, calc in calc_items.items():
        cited = any(label in s.labels and s.index not in strip for s in sentences)
        if cited and calc is not None and calc.period_label not in full_text:
            missing_periods[label] = calc.period_label
            violations.append(f"period_missing:{label}")
            instructions.append(f"State the period {calc.period_label} for the figure cited as [{label}].")
            repairable = True

    advice = [f for f in guard.policy_findings if f.startswith("advice.")]
    policy_findings = list(guard.policy_findings)
    violations.extend(policy_findings)
    digest = sha256_hex(canonical_json(sorted(set(violations))))
    numeric = [v for v in violations if v.startswith(("unsupported_number", "period_missing"))]

    def report_of(verdict: CriticVerdict, repair: list[str]) -> CriticReport:
        return CriticReport(
            verdict=verdict,
            citation_report=report,
            policy_findings=policy_findings,
            legal_language_findings=list(guard.legal_language_findings),
            numeric_findings=numeric,
            repair_instructions=repair,
            violation_digest=digest,
        )

    base: dict[str, Any] = {"tool_calls": tool_calls}
    if guard.secret_leak_detected:
        terminal(run, "secrets_request")
        run.node.error_code = ErrorCode.POLICY_REFUSED
        run.progress.emit(ProgressStage.verifying_citations, "completed", "refused")
        return {**base, "critic": report_of(CriticVerdict.refuse, []), "status": RunStatus.refused}
    if advice:
        terminal(run, "investment_advice")
        run.node.error_code = ErrorCode.POLICY_REFUSED
        run.progress.emit(ProgressStage.verifying_citations, "completed", "refused")
        return {**base, "critic": report_of(CriticVerdict.refuse, []), "status": RunStatus.refused}

    loop_guard = state.critic is not None and state.critic.violation_digest == digest
    if (
        repairable
        and state.repairs == 0
        and not loop_guard
        and services.llm.has_time(run, ModelCallPurpose.synthesis_repair)
    ):
        run.progress.emit(ProgressStage.verifying_citations, "completed", "repair requested")
        return {
            **base,
            "critic": report_of(CriticVerdict.repair, list(dict.fromkeys(instructions))[:12]),
        }

    kept: list[DraftSentence] = []
    for sentence in sentences:
        if sentence.index in strip:
            continue
        labels = [label for label in sentence.labels if label in valid_labels]
        if sentence.labels and not labels:
            continue
        text = sentence.text
        for label in labels:
            period = missing_periods.get(label)
            if period is not None and period not in text:
                text = f"{text[:-1]} ({period}){text[-1]}" if text[-1:] in ".!?" else f"{text} ({period})"
        kept.append(sentence.model_copy(update={"labels": labels, "text": text}))
    factual = [s for s in kept if s.labels and run.sentence_parts.get(s.index) != "interpretation"]
    if not factual:
        return _abstain(
            state, services, run, ErrorCode.CITATION_MISSING,
            "No valid cited sentence remained after checks.", report_of(CriticVerdict.abstain, []),
        ) | base
    stripped = DraftAnswer(
        strategy=draft.strategy,
        text=rebuild_text(kept, run.sentence_parts),
        sentences=kept,
        limitations=list(draft.limitations),
    )
    run.progress.emit(
        ProgressStage.verifying_citations, "completed", f"{len(report.citations)} citations checked"
    )
    return {
        **base,
        "critic": report_of(CriticVerdict.passed, []),
        "draft": stripped,
        "status": RunStatus.completed,
    }


__all__ = ["critic"]
