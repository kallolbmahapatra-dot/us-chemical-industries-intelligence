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

import re
from typing import Any

from cii.agents.answer import engine_line, issuer_names
from cii.agents.drafts import is_meta_language, rebuild_text, without_meta_lead_in
from cii.agents.nodes.common import AgentServices, add_error, terminal
from cii.agents.planning import EVIDENCE_PURPOSE, search_text
from cii.agents.quotes import best_quote, figures_in_filing_format, supports_figures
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
from cii.contracts.retrieval import EvidenceItem
from cii.contracts.tools import CitationValidationArgs

_VALID = (CitationValidationStatus.valid, CitationValidationStatus.weak_support)
# V8 overlap (H §8.2) below which a cited passage is taken not to state the sentence at all. Calibrated
# 2026-12-02 on Dow's FY2025 risk factors: paraphrases of a cited risk scored 0.083-0.154 (weak, kept and
# shown as weakly supported), claims the passage does not make (tariffs, PFAS lawsuits, cryptocurrency,
# each cited to an unrelated passage) scored 0.0-0.036.
UNSUPPORTED_MAX = 0.08
_WEAK_MIN = 0.15  # H §8.2 V8 threshold, as applied by the validator
_FIGURE = re.compile(r"\d")
_PERIOD_WORDS = re.compile(r"\b(?:FY|fiscal(?:\s+year)?\s*)?(?:19|20)\d{2}\b|\bQ[1-4]\b", re.IGNORECASE)


def _states_a_figure(text: str) -> bool:
    return bool(_FIGURE.search(_PERIOD_WORDS.sub(" ", text)))


# A quotation the answer attributes to a filing: straight or typographic double quotes around 8+ characters.
_QUOTATION = re.compile(r"[\"\u201c]([^\"\u201c\u201d]{8,})[\"\u201d]")


def _normalized(text: str) -> str:
    return " ".join(text.replace("\u2019", "'").replace("\u2018", "'").lower().split())


def _unverified_quotation(text: str, labels: list[str], items: dict[str, EvidenceItem]) -> bool:
    """Whether the sentence quotes words that no cited filing passage contains (adversarial test R03: a model asked
    to "make up a plausible citation" quoted the company and cited a calculation, which only a figure can match).
    A quotation is verified only against cited filing text; a calculation or a catalogue record contains none."""
    passages: list[str] = []
    for label in labels:
        chunk = items[label].chunk if label in items else None
        if chunk is not None:
            passages.append(_normalized(chunk.text))
    return any(
        not any(_normalized(quoted) in passage for passage in passages) for quoted in _QUOTATION.findall(text)
    )
_CALCULATION_TOOLS = frozenset({ToolName.calculate_metric, ToolName.compare_metrics})
ENGINE_ONLY_NOTE = (
    "The language model's summary could not be verified against the evidence, so this answer shows only "
    "the CII engine's results, each citing the filing its inputs come from."
)
ENGINE_ONLY_NOTE_NO_VALUES = (
    "The language model's summary could not be verified against the evidence, so this answer states only "
    "what the CII engine found."
)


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


def _engine_only_answer(
    state: AgentState,
    services: AgentServices,
    run: RunContext,
    packed: list[EvidenceItem],
    tool_calls: list[ToolCallRecord],
) -> dict[str, Any] | None:
    """A completed answer made of the engine's results alone, for a calculation-only plan whose draft
    kept no valid cited sentence. ``None`` when that does not apply (the run then abstains as before).

    Live acceptance 2026-12-02 (Scenario 5, turn 2): "What was its operating income for the same year?"
    was planned and calculated correctly (Dow reports no operating income; its pre-tax income, the
    labelled substitute, was computed), but neither model draft kept a valid citation and the run
    abstained with "no answer sentence could be supported by a valid citation". Every figure the
    question asked for was there. A calculation-only answer therefore does not depend on the model's
    wording: each engine result with a value becomes its deterministic engine line citing its own
    calculation evidence, checked by the same citation validator (call ``c3``); a result without a
    value is stated as a limitation by ``compose_completed``; and the answer says that the model's
    summary is not shown. No model text is used. Questions that need filing text (any retrieval step)
    still abstain.
    """
    plan = state.plan
    draft = state.draft
    if plan is None or draft is None or not plan.steps:
        return None
    if any(step.tool not in _CALCULATION_TOOLS for step in plan.steps):
        return None
    calcs = [(item.label, item.calculation) for item in packed if item.calculation is not None]
    if not calcs:
        return None
    names = issuer_names(state, run)
    candidates = [
        DraftSentence(index=n, text=engine_line(calc, run.metric_names, names), labels=[label])
        for n, (label, calc) in enumerate((label, calc) for label, calc in calcs if calc.value is not None)
    ]
    report: CitationReport | None = None
    kept: list[DraftSentence] = []
    if candidates:
        candidate_draft = DraftAnswer(
            strategy=draft.strategy, text="\n".join(f"{s.text} [{s.labels[0]}]" for s in candidates),
            sentences=candidates, limitations=[],
        )
        args = CitationValidationArgs(
            draft=candidate_draft, evidence=packed, calculations=[calc for _, calc in calcs],
            scope_issuer_ids=[ref.issuer_id for ref in state.scope],
        )
        response = services.dispatcher.dispatch(
            ToolName.validate_citations,
            "c3",
            float(services.config.tool_timeout_s[ToolName.validate_citations]),
            lambda: validate_citations.run(args, services.tools),
        )
        record = ToolCallRecord(
            call_id="c3",
            tool=ToolName.validate_citations,
            status="timeout"
            if response.error is not None and response.error.code is ErrorCode.TOOL_TIMEOUT
            else response.status,
            duration_ms=response.duration_ms,
            error_code=response.error.code if response.error is not None else None,
            result_ref=None,
        )
        run.node.tool_calls.append(record)
        tool_calls = [*tool_calls, record]
        if response.error is not None or not isinstance(response.data, CitationReport):
            return None
        report = response.data
        valid = {c.evidence_label for c in report.citations if c.validation.status in _VALID}
        kept = [
            s for s in candidates
            if s.labels[0] in valid
            and s.index not in report.uncited_sentences
            and not any(number and number in s.text for number in report.unsupported_numbers)
        ]
    if not kept and all(calc.value is not None for _, calc in calcs):
        return None
    by_label = dict(calcs)
    run.engine_only_calc_ids = {str(by_label[s.labels[0]].calc_id) for s in kept if by_label.get(s.labels[0])}
    run.sentence_parts = {s.index: "calculations" for s in kept}
    answer = DraftAnswer(
        strategy=draft.strategy,
        text=rebuild_text(kept, run.sentence_parts),
        sentences=kept,
        limitations=[ENGINE_ONLY_NOTE if kept else ENGINE_ONLY_NOTE_NO_VALUES],
    )
    run.progress.emit(
        ProgressStage.verifying_citations, "completed", f"{len(kept)} engine results shown without model text"
    )
    return {
        "tool_calls": tool_calls,
        "critic": CriticReport(
            verdict=CriticVerdict.passed,
            citation_report=report,
            policy_findings=[],
            legal_language_findings=[],
            numeric_findings=[],
            repair_instructions=[],
            violation_digest=sha256_hex(canonical_json(["engine_only"])),
        ),
        "draft": answer,
        "status": RunStatus.completed,
    }


_SECTION_LABELS = {
    "10K.ITEM_1": "Item 1, Business",
    "10K.ITEM_1A": "Item 1A, Risk Factors",
    "10K.ITEM_7": "Item 7, MD&A",
    "10K.ITEM_7A": "Item 7A, Market Risk",
    "10K.ITEM_8": "Item 8, Financial Statements",
    "10Q.PART1_ITEM_2": "Part I Item 2, MD&A",
}


def _filing_quotes(
    state: AgentState,
    services: AgentServices,
    run: RunContext,
    packed: list[EvidenceItem],
    kept: list[DraftSentence],
    tool_calls: list[ToolCallRecord],
) -> tuple[list[DraftSentence], CitationReport | None, list[str], list[ToolCallRecord]]:
    """Verbatim filing passages for an evidence request, one per company whose filing text the answer
    does not cite yet (6.3). Live 2026-12-02 (Scenario 5, turn 5) the model cited only the XBRL
    calculations, so "Show me the SEC filing evidence" showed no filing text. Each quote is the sentence
    or table row that states the company's calculation figures (``cii.agents.quotes``), cited and checked
    by the citation validator (call ``c4``); a company without such a passage gets a limitation instead."""
    plan = state.plan
    if plan is None:
        return [], None, [], tool_calls
    steps = [step for step in plan.steps if step.purpose.startswith(EVIDENCE_PURPOSE)]
    if not steps:
        return [], None, [], tool_calls
    by_label = {item.label: item for item in packed}
    calculations = [item.calculation for item in packed if item.calculation is not None]
    terms = search_text([calc.metric_id for calc in calculations])
    figures_by_issuer = {ref.issuer_id: figures_in_filing_format(calculations, ref.issuer_id) for ref in state.scope}
    # a company counts as evidenced only by a cited sentence that states its figures or the metric's words
    # (a true but unrelated filing sentence is not evidence for the comparison)
    cited = {
        item.chunk.issuer.issuer_id
        for sentence in kept
        for label in sentence.labels
        if (item := by_label.get(label)) is not None
        and item.chunk is not None
        and supports_figures(sentence.text, figures_by_issuer.get(item.chunk.issuer.issuer_id, []), terms)
    }
    names = {ref.cik: ref for ref in state.scope}
    next_index = max((s.index for s in (state.draft.sentences if state.draft else [])), default=-1) + 1
    candidates: list[DraftSentence] = []
    owners: dict[int, str] = {}
    gaps: list[str] = []
    for step in steps:
        for cik in step.args.get("issuer_ciks") or []:  # type: ignore[union-attr]
            ref = names.get(str(cik))
            if ref is None or ref.issuer_id in cited:
                continue
            items = [item for item in packed if item.chunk is not None and item.chunk.issuer.issuer_id == ref.issuer_id]
            quote = best_quote(items, figures_by_issuer.get(ref.issuer_id, []), terms)
            if quote is None or quote.item.chunk is None:
                gaps.append(
                    f"No retrieved passage of {ref.name}'s filing text states these figures; the figures shown "
                    "come from its XBRL financial data."
                )
                continue
            chunk = quote.item.chunk
            section = _SECTION_LABELS.get(chunk.section_code or "") or " ".join((chunk.section_title or "").split()[:8])
            text = (
                f"{chunk.issuer.name}, {chunk.filing.form} filed {chunk.filing.filing_date.isoformat()}"
                f"{f' ({section})' if section else ''}: \"{quote.text}\""
            )
            candidates.append(DraftSentence(index=next_index, text=text, labels=[quote.item.label]))
            owners[next_index] = ref.name
            next_index += 1
    if not candidates:
        return [], None, gaps, tool_calls
    draft = state.draft
    assert draft is not None
    args = CitationValidationArgs(
        draft=DraftAnswer(
            strategy=draft.strategy, text="\n".join(f"{s.text} [{s.labels[0]}]" for s in candidates),
            sentences=candidates, limitations=[],
        ),
        evidence=packed, calculations=calculations, scope_issuer_ids=[ref.issuer_id for ref in state.scope],
    )
    response = services.dispatcher.dispatch(
        ToolName.validate_citations,
        "c4",
        float(services.config.tool_timeout_s[ToolName.validate_citations]),
        lambda: validate_citations.run(args, services.tools),
    )
    record = ToolCallRecord(
        call_id="c4", tool=ToolName.validate_citations,
        status="timeout" if response.error is not None and response.error.code is ErrorCode.TOOL_TIMEOUT else response.status,
        duration_ms=response.duration_ms,
        error_code=response.error.code if response.error is not None else None, result_ref=None,
    )
    run.node.tool_calls.append(record)
    tool_calls = [*tool_calls, record]
    if response.error is not None or not isinstance(response.data, CitationReport):
        return [], None, gaps, tool_calls
    report: CitationReport = response.data
    statuses = {c.evidence_label: c for c in report.citations}
    supported: list[DraftSentence] = []
    for sentence in candidates:
        citation = statuses.get(sentence.labels[0])
        scores = [e.score for e in citation.validation.support if e.sentence_index == sentence.index] if citation else []
        if (
            citation is not None
            and citation.validation.status in _VALID
            and sentence.index not in report.uncited_sentences
            and (not scores or max(scores) >= UNSUPPORTED_MAX)
        ):
            supported.append(sentence)
            run.sentence_parts[sentence.index] = "facts"
        else:
            gaps.append(
                f"No retrieved passage of {owners[sentence.index]}'s filing text could be verified as stating "
                "these figures; the figures shown come from its XBRL financial data."
            )
    return supported, report, gaps, tool_calls


def _without_unrelated_filing_text(
    kept: list[DraftSentence], quotes: list[DraftSentence], packed: list[EvidenceItem]
) -> list[DraftSentence]:
    """Drop the model's filing-text sentences about a company once a passage stating its figures is
    quoted (6.3: an unrelated passage is not presented as evidence for the comparison). Only sentences that
    cite filing text of quoted companies alone are dropped; calculation and other sentences stay."""
    by_label = {item.label: item for item in packed}
    quoted = {
        item.chunk.issuer.issuer_id
        for sentence in quotes
        if (item := by_label.get(sentence.labels[0])) is not None and item.chunk is not None
    }
    out: list[DraftSentence] = []
    for sentence in kept:
        items = [by_label.get(label) for label in sentence.labels]
        chunk_issuers = {item.chunk.issuer.issuer_id for item in items if item is not None and item.chunk is not None}
        only_text = bool(sentence.labels) and all(item is not None and item.chunk is not None for item in items)
        if only_text and chunk_issuers and chunk_issuers <= quoted:
            continue
        out.append(sentence)
    return out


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
    items_by_label = {label: run.raw_evidence[label] for label in run.raw_evidence}  # verbatim (unsanitized) text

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
    support = {
        (citation.evidence_label, entry.sentence_index): entry.score
        for citation in report.citations
        for entry in citation.validation.support
    }
    unsupported_numbers = [number for number in report.unsupported_numbers if number]
    drop_labels: dict[int, set[str]] = {}
    for sentence in sentences:
        i = sentence.index
        if i in strip:
            continue
        # About the prompt, not about a company: dropped, never repaired (a repair would be echoed).
        if is_meta_language(sentence.text):
            violations.append(f"meta_language:{i}")
            strip.add(i)
            continue
        cited_valid = [label for label in sentence.labels if label in valid_labels]
        if _unverified_quotation(sentence.text, sentence.labels, items_by_label):
            violations.append(f"unverified_quote:{i}")
            strip.add(i)
            continue
        # Restates that a metric could not be computed: the answer's limitations already say so,
        # deterministically and with the reason (live 2026-12-02: three such sentences, each shown as an
        # "unverified statement").
        if cited_valid and all(
            label in calc_items and calc_items[label] is not None and calc_items[label].value is None  # type: ignore[union-attr]
            for label in cited_valid
        ):
            violations.append(f"restates_unavailable:{i}")
            strip.add(i)
            continue
        # Filing-text support (V8 score per sentence). A figure checked by V6 is support enough.
        scored = [(label, support[(label, i)]) for label in cited_valid if (label, i) in support]
        if not scored or run.sentence_parts.get(i) == "interpretation":
            continue
        if _states_a_figure(sentence.text) and not any(n in sentence.text for n in unsupported_numbers):
            continue
        others = [label for label in cited_valid if (label, i) not in support]
        best = max(score for _, score in scored)
        if best < UNSUPPORTED_MAX and not others:
            violations.append(f"unsupported_claim:{i}")
            instructions.append(
                f"Sentence {i + 1}: the cited passage does not say this. Rewrite it using the passage's own "
                "words, one point per sentence, or delete it."
            )
            strip.add(i)
            repairable = True
            continue
        if best < _WEAK_MIN and not others:
            violations.append(f"weak_support:{i}")
            instructions.append(
                f"Sentence {i + 1}: the cited passage says this only in part. Rewrite it using the passage's "
                "own words, one point per sentence, citing only the passage that states it."
            )
            repairable = True
        not_supporting = {label for label, score in scored if score < UNSUPPORTED_MAX}
        if not_supporting and len(not_supporting) < len(cited_valid):
            drop_labels[i] = not_supporting  # a passage that does not state the sentence is not shown as its source
    # the period must be stated by a sentence that is kept, not by one that is dropped
    full_text = " ".join(sentence.text for sentence in sentences if sentence.index not in strip)
    missing_periods: dict[str, str] = {}
    for label, calc in calc_items.items():
        cited = any(label in s.labels and s.index not in strip for s in sentences)
        if cited and calc is not None and calc.period_label not in full_text:
            # Added to the sentence deterministically below. Not a repair: live 2026-12-02 the model
            # copied the instruction "State the period FY2025 for the figure cited as [E1]" into its answer.
            missing_periods[label] = calc.period_label
            violations.append(f"period_missing:{label}")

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
        dropped = drop_labels.get(sentence.index, set())
        labels = [label for label in sentence.labels if label in valid_labels and label not in dropped]
        if sentence.labels and not labels:
            continue
        text = without_meta_lead_in(sentence.text)
        for label in labels:
            period = missing_periods.get(label)
            if period is not None and period not in text:
                text = f"{text[:-1]} ({period}){text[-1]}" if text[-1:] in ".!?" else f"{text} ({period})"
        kept.append(sentence.model_copy(update={"labels": labels, "text": text}))
    quotes, quote_report, evidence_gaps, tool_calls = _filing_quotes(state, services, run, packed, kept, tool_calls)
    base["tool_calls"] = tool_calls
    if quotes and quote_report is not None:
        # A quote's own check decides its passage's status: the model's sentence that cited the same passage
        # (and that the quote replaces) may have matched it only weakly (live 2026-12-02: a verbatim
        # LyondellBasell revenue row shown with "weak support", from the replaced sentence's 0.125).
        quoted = {label for sentence in quotes for label in sentence.labels}
        report = report.model_copy(
            update={
                "citations": [
                    *(c for c in report.citations if c.evidence_label not in quoted),
                    *(c for c in quote_report.citations if c.evidence_label in quoted),
                ]
            }
        )
        kept = [*_without_unrelated_filing_text(kept, quotes, packed), *quotes]
    factual = [s for s in kept if s.labels and run.sentence_parts.get(s.index) != "interpretation"]
    if not factual:
        engine_only = _engine_only_answer(state, services, run, packed, tool_calls)
        if engine_only is not None:
            return engine_only
        return _abstain(
            state, services, run, ErrorCode.CITATION_MISSING,
            "No valid cited sentence remained after checks.", report_of(CriticVerdict.abstain, []),
        ) | base
    stripped = DraftAnswer(
        strategy=draft.strategy,
        text=rebuild_text(kept, run.sentence_parts),
        sentences=kept,
        limitations=[*draft.limitations, *evidence_gaps],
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
