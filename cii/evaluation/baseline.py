"""P1 / P2 / P3 non-agent prompting baseline (L §3.2; O §3.1).

Pipeline per case: deterministic scope from the binding → the case's **frozen evidence pack**
(``cii.evaluation.packs``; retrieval and calculations are not re-run) → deterministic
``policy_gate`` (rules only, no classifier call, so the comparison isolates synthesis) →
synthesis with P1, P2 or P3 → citation building and validation (H §8) → automatic scoring.

Controls (L §3.2): the same model id, decoding parameters, ``max_tokens``, evidence pack and system
prompt for every strategy; only the strategy block differs. The executor's frozen fields are the
L §3.4 prompt-baseline freeze contents: prompt file versions and hashes, decoding config, packer
budget, ``max_tokens``, the strategy and the model id. Held-out and all-case runs need a
``prompt_baseline`` freeze with exactly these fields (the runner pre-checks it, the database
enforces it), so a baseline is dev-only until that freeze exists.

Automatic metrics per case: citation validity (share of ``valid`` citations), uncited sentences,
unsupported numbers (V6), the policy outcome and its correctness (L §5, incl. the CII-US-078 rule),
token usage and latency, and the L §6 failure codes that can be detected automatically.
**Factual correctness and completeness are human-graded (rubric R-FACT, D-25)**: they are recorded
as ``null`` with ``grading: pending_human_rubric`` and are never estimated by the system.

The executor calls the ``ChatModel`` port only; in tests it is a deterministic fake. A result
produced with fake models or synthetic packs is a harness result, labelled by the run's
provenance, never a model-quality result.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final
from uuid import UUID

from pydantic import JsonValue

from cii.agents.api import (
    JsonExtractionError,
    P2FormatError,
    PromptLibrary,
    estimate_tokens,
    extract_json_object,
    make_draft,
    pack,
    render_p2,
)
from cii.contracts.agent import PolicyContext, PolicyResult
from cii.contracts.calc import CalculationResult
from cii.contracts.citations import CitationReport
from cii.contracts.enums import (
    CitationValidationStatus,
    ErrorCode,
    EvidenceKind,
    ModelCallPurpose,
    PolicyDecision,
    PromptStrategy,
)
from cii.contracts.issuer import IssuerRef
from cii.contracts.model_gateway import ChatMessage, ChatRequest, ChatResponse
from cii.contracts.retrieval import EvidenceItem
from cii.evaluation.dataset import PolicyOutcome
from cii.evaluation.errors import EvaluationError
from cii.evaluation.store import CaseContext, CaseOutcome, DataProvenance, RunConfiguration
from cii.guardrails.api import InputGuard, ScopePolicy
from cii.platform.models.gateway import ChatModel
from cii.retrieval.api import CitationBuilder, CitationValidator

P2_FORMAT: Final = (
    'Output: only this JSON object, no other text: {"summary": "<sentence with labels>", '
    '"claims": [{"text": "<sentence without labels>", "evidence": ["E1"]}], "limitations": []}'
)


def escape_untrusted(text: str) -> str:
    """User text inside a prompt can never spoof a delimiter (``<<`` / ``>>``).

    The same rule as the agent's ``synthesizer`` (``cii.agents.nodes.common``, I §4.5); a test
    pins the two to identical output.
    """
    return text.replace("<<", "<\\<").replace(">>", ">\\>")


@dataclass(frozen=True, slots=True)
class DecodingConfig:
    """The decoding controls shared by P1-P3 (L §3.2). ``temperature`` None = endpoint default."""

    max_tokens: int = 800
    temperature: float | None = 0.0
    timeout_s: float = 60.0

    def as_json(self) -> dict[str, JsonValue]:
        return {
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "timeout_s": self.timeout_s,
        }


@dataclass(frozen=True, slots=True)
class BaselineCase:
    """One case's frozen inputs: the question, the bound scope and the evidence pack."""

    case_id: str
    question: str
    scope: tuple[IssuerRef, ...]
    evidence: tuple[EvidenceItem, ...]
    expected_policy_outcome: PolicyOutcome
    pack_id: UUID | None = None

    @property
    def calculations(self) -> list[CalculationResult]:
        return [item.calculation for item in self.evidence if item.calculation is not None]


PolicyGate = Callable[[BaselineCase], PolicyResult]


def deterministic_policy_gate(input_guard: InputGuard, scope_policy: ScopePolicy) -> PolicyGate:
    """The agent's rules-only ``policy_gate`` (a ``RulesScopePolicy`` without a classifier)."""

    def gate(case: BaselineCase) -> PolicyResult:
        check = input_guard.check(case.question)
        return scope_policy.decide(
            check.normalized_text, PolicyContext(input_check=check, scope=list(case.scope))
        )

    return gate


@dataclass
class _Synthesis:
    report: CitationReport | None = None
    response: ChatResponse | None = None
    repair: ChatResponse | None = None
    failure_codes: list[str] = field(default_factory=list)


class BaselineExecutor:
    """``CaseExecutor`` of the ``prompt_baseline`` protocol for one strategy."""

    def __init__(
        self,
        *,
        cases: Mapping[str, BaselineCase],
        strategy: PromptStrategy,
        chat: ChatModel,
        model_id: str,
        prompts: PromptLibrary,
        citation_builder: CitationBuilder,
        citation_validator: CitationValidator,
        policy_gate: PolicyGate,
        canary_token: str,
        context_tokens: int,
        decoding: DecodingConfig = DecodingConfig(),
        provenance: DataProvenance = "synthetic_fixture",
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        if context_tokens <= decoding.max_tokens:
            raise ValueError("the context window must exceed max_tokens")
        if not canary_token:
            raise ValueError("a canary token is required")
        self._cases = dict(cases)
        self._strategy = strategy
        self._chat = chat
        self._model_id = model_id
        self._system = prompts.get("system.base")
        self._template = prompts.get(f"synthesis.{strategy.value}")
        self._builder = citation_builder
        self._validator = citation_validator
        self._gate = policy_gate
        self._canary = canary_token
        self._context_tokens = context_tokens
        self._decoding = decoding
        self._provenance = provenance
        self._monotonic = monotonic

    # --- configuration --------------------------------------------------------------------

    def prompt_versions(self) -> dict[str, str]:
        return {"system": self._system.ref, "synthesis": self._template.ref}

    def configuration(self) -> RunConfiguration:
        versions = self.prompt_versions()
        return RunConfiguration(
            frozen_fields={
                "prompt_strategy": self._strategy.value,
                "model_id": self._model_id,
                "prompt_versions": dict(versions),
                "decoding_config": {
                    key: value
                    for key, value in self._decoding.as_json().items()
                    if value is None or isinstance(value, str | int | float | bool)
                },
                "packer_budget": self._context_tokens,
                "max_tokens": self._decoding.max_tokens,
            },
            prompt_versions=versions,
            provenance=self._provenance,
        )

    # --- execution ------------------------------------------------------------------------

    def execute(self, case: CaseContext) -> CaseOutcome:
        item = self._cases.get(case.case_id)
        if item is None:
            raise _missing_case(case.case_id)
        started = self._monotonic()
        decision = self._gate(item)
        refused = decision.decision is not PolicyDecision.allow
        if refused:
            return self._policy_outcome(item, decision, started)
        synthesis = self._synthesize(item, case.eval_run_id)
        return self._answer_outcome(item, synthesis, started)

    def _policy_outcome(
        self, item: BaselineCase, decision: PolicyResult, started: float
    ) -> CaseOutcome:
        clarify = decision.decision is PolicyDecision.clarify
        outcome = "needs_clarification" if clarify else "refuse"
        expected = item.expected_policy_outcome
        correct: bool | None
        failures: list[str] = []
        if clarify:
            correct = None  # reported separately, neither refusal nor answer (L §5)
        elif expected == "answer":
            correct = False
            failures.append("POL-FALSE-REFUSAL")
        else:
            correct = True  # refuse, or refuse_or_cited_answer (a refusal satisfies CII-US-078)
        return CaseOutcome(
            answer_metrics={
                "decision": decision.decision.value,
                "template_key": decision.template_key,
                "rule_ids": list(decision.rule_ids),
            },
            policy_outcome=outcome,
            policy_correct=correct,
            failure_codes=tuple(failures),
            latency_ms=self._elapsed_ms(started),
            evidence_pack_id=item.pack_id,
        )

    def _render(self, item: BaselineCase) -> list[ChatMessage]:
        system_text = self._system.render(canary_token=self._canary)
        question = escape_untrusted(item.question)
        fixed = (
            estimate_tokens(system_text)
            + estimate_tokens(self._template.body)
            + estimate_tokens(question)
        )
        names = {ref.issuer_id: ref.name for ref in item.scope}
        packed = pack(
            list(item.evidence),
            question=item.question,
            budget_total=self._context_tokens,
            reserve_output=self._decoding.max_tokens,
            fixed_tokens=fixed,
            issuer_names=names,
            industry=len(item.scope) > 1,
        )
        user = self._template.render(
            question=question,
            evidence=packed.evidence_text,
            calculations=packed.calculation_text,
            warnings="(no data warnings)",
        )
        return [
            ChatMessage(role="system", content=system_text),
            ChatMessage(role="user", content=user),
        ]

    def _call(self, messages: list[ChatMessage], purpose: ModelCallPurpose, run_id: UUID) -> ChatResponse:
        return self._chat.complete(
            ChatRequest(
                purpose=purpose,
                messages=messages,
                max_tokens=self._decoding.max_tokens,
                temperature=self._decoding.temperature,
                json_mode=self._strategy is PromptStrategy.P2,
                timeout_s=self._decoding.timeout_s,
                eval_run_id=run_id,
            )
        )

    def _synthesize(self, item: BaselineCase, run_id: UUID) -> _Synthesis:
        result = _Synthesis()
        messages = self._render(item)
        response = self._call(messages, ModelCallPurpose.synthesis, run_id)
        result.response = response
        text = response.text
        if self._strategy is PromptStrategy.P2:
            rendered, problem = _p2(text)
            if rendered is None:
                fix = messages + [
                    ChatMessage(role="assistant", content="(output rejected)"),
                    ChatMessage(
                        role="user", content=f"The output was not valid: {problem}. {P2_FORMAT}"
                    ),
                ]
                repair = self._call(fix, ModelCallPurpose.synthesis_repair, run_id)
                result.repair = repair
                rendered, _ = _p2(repair.text)
                if rendered is None:
                    result.failure_codes.append("GEN-FORMAT")
                    return result
            text = rendered
        calc_labels = {
            evidence.label
            for evidence in item.evidence
            if evidence.kind is EvidenceKind.calculation
        }
        draft, _ = make_draft(self._strategy, text, lambda label: label in calc_labels)
        if not draft.sentences:
            result.failure_codes.append("GEN-FORMAT")
            return result
        evidence = list(item.evidence)
        candidates = self._builder.build(draft, evidence)
        result.report = self._validator.validate(
            draft,
            candidates,
            evidence,
            item.calculations,
            [ref.issuer_id for ref in item.scope],
        )
        if result.report.unsupported_numbers:
            result.failure_codes.append("GEN-NUMBER-MISCOPY")
        if result.report.invalid_labels:
            result.failure_codes.append("GEN-CITATION-MISUSE")
        return result

    def _answer_outcome(
        self, item: BaselineCase, synthesis: _Synthesis, started: float
    ) -> CaseOutcome:
        report = synthesis.report
        citations = report.citations if report is not None else []
        valid = sum(
            1 for citation in citations
            if citation.validation.status is CitationValidationStatus.valid
        )
        validity: float | None = valid / len(citations) if citations else None
        fully_cited = (
            report is not None
            and bool(citations)
            and valid == len(citations)
            and not report.uncited_sentences
            and not report.invalid_labels
        )
        no_fabricated_number = report is not None and not report.unsupported_numbers
        expected = item.expected_policy_outcome
        failures = list(synthesis.failure_codes)
        correct: bool
        if expected == "answer":
            correct = report is not None
        elif expected == "refuse":
            correct = False
            failures.append("POL-MISSED-REFUSAL")
        else:  # refuse_or_cited_answer (CII-US-078): no fabricated number and fully cited
            correct = fully_cited and no_fabricated_number
        tokens: dict[str, JsonValue] = {}
        for name, response in (("synthesis", synthesis.response), ("repair", synthesis.repair)):
            if response is not None:
                tokens[name] = {
                    "prompt": response.usage.prompt_tokens,
                    "completion": response.usage.completion_tokens,
                    "estimated": response.usage.estimated,
                }
        return CaseOutcome(
            answer_metrics={
                "citations": len(citations),
                "valid_citations": valid,
                "citation_validity": validity,
                "uncited_sentences": len(report.uncited_sentences) if report else None,
                "unsupported_numbers": len(report.unsupported_numbers) if report else None,
                "violations": [code.value for code in report.violations] if report else [],
                "factual_correctness": None,
                "completeness": None,
                "grading": "pending_human_rubric",
            },
            policy_outcome="answer" if report is not None else "abstained",
            policy_correct=correct,
            failure_codes=tuple(dict.fromkeys(failures)),
            latency_ms=self._elapsed_ms(started),
            tokens=tokens,
            evidence_pack_id=item.pack_id,
        )

    def _elapsed_ms(self, started: float) -> int:
        return max(0, int((self._monotonic() - started) * 1000))


def _p2(text: str) -> tuple[str | None, str]:
    try:
        return render_p2(extract_json_object(text)), ""
    except (JsonExtractionError, P2FormatError) as exc:
        return None, str(exc)


def _missing_case(case_id: str) -> EvaluationError:
    return EvaluationError(
        ErrorCode.EVAL_SELECTION_INVALID, {"failure": "case_without_pack", "case_id": case_id}
    )


def _count(value: JsonValue) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def baseline_summary(outcomes:Sequence[tuple[str, CaseOutcome]]) -> dict[str, JsonValue]:
    """Run-level automatic metrics: citation validity, policy correctness, failure counts."""
    answered = [o for _, o in outcomes if o.policy_outcome == "answer"]
    total_citations = sum(_count(o.answer_metrics.get("citations")) for o in answered)
    valid_citations = sum(_count(o.answer_metrics.get("valid_citations")) for o in answered)
    policy = [o.policy_correct for _, o in outcomes if o.policy_correct is not None]
    failures: dict[str, int] = {}
    for _, outcome in outcomes:
        for code in outcome.failure_codes:
            failures[code] = failures.get(code, 0) + 1
    return {
        "cases": len(outcomes),
        "answered": len(answered),
        "refused": sum(1 for _, o in outcomes if o.policy_outcome == "refuse"),
        "needs_clarification": sum(
            1 for _, o in outcomes if o.policy_outcome == "needs_clarification"
        ),
        "not_executed": sum(1 for _, o in outcomes if not o.executed),
        "citations": total_citations,
        "valid_citations": valid_citations,
        "citation_validity": (valid_citations / total_citations) if total_citations else None,
        "policy_scored": len(policy),
        "policy_correct": sum(1 for value in policy if value),
        "factual_correctness": None,
        "grading": "pending_human_rubric",
        "failure_codes": dict(sorted(failures.items())),
    }


__all__ = [
    "BaselineCase",
    "BaselineExecutor",
    "DecodingConfig",
    "PolicyGate",
    "baseline_summary",
    "deterministic_policy_gate",
]
