"""Evidence labels, delimiting and packing (I §4.4-§4.5; H §7; K §5.2-§5.3).

* Labels ``E1…En`` are assigned in a deterministic order: plan step order, then the order of the
  tool result (retrieval rank, comparison cell order).
* Every evidence block is wrapped as ``<<EVIDENCE E3 — untrusted filing text>> … <<END E3>>``
  (facts and catalogue records name their own kind); the text inside was neutralized by the
  ``EvidenceSanitizer``. Accession numbers and URLs are never rendered (the model must not copy
  them).
* ``pack`` is a pure function of its inputs (H §7): ``evidence_budget = budget_total −
  reserve_output − fixed − safety`` with ``safety = 10 %``; items are packed in label order (for
  industry research first the best item of every issuer, then the rest); an item that does not
  fit is reduced to its highest-scoring sentences (in-chunk BM25 against the question) with an
  ellipsis marker; items that still do not fit are dropped and recorded.
* Chunks with ``injection_risk = high`` are excluded unless the question is explicitly about such
  text and they are the only evidence (K §5.2); then they are still delimited and never followed.
* Calculations are packed as a compact table (label, metric, issuer, period, value, unit, status,
  inputs); a value the engine could not compute is shown as not computable with its reason.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from uuid import UUID

from cii.agents.llm import estimate_tokens
from cii.contracts.calc import CalculationResult
from cii.contracts.calc_labels import SUBSTITUTES, uses_net_income_including_nci
from cii.contracts.enums import CalcStatus, EvidenceKind
from cii.contracts.retrieval import EvidenceItem

ELLIPSIS = " […] "
_QUESTION_ABOUT_EMBEDDED_TEXT = re.compile(
    r"\b(?:prompt\s+injection|injection\s+(?:text|attempt)|embedded\s+instructions?|"
    r"hidden\s+(?:text|instructions?)|instructions?\s+(?:addressed|directed)\s+to\s+"
    r"(?:an?\s+)?(?:ai|assistant|language\s+model))\b",
    re.IGNORECASE,
)
_WORD = re.compile(r"[a-z0-9]+")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_STOP = frozenset(
    ["a", "an", "and", "are", "as", "at", "be", "by", "did", "do", "does", "for", "from", "has", "have", "how", "in", "is", "it", "its", "of", "on", "or", "the", "to", "was", "were", "what", "when", "which", "who", "why", "with", "their", "this", "that", "these", "those", "about", "any"]
)


def label_items(items: Iterable[EvidenceItem]) -> list[EvidenceItem]:
    """Relabel ``items`` as ``E1…En`` in iteration order."""
    return [item.model_copy(update={"label": f"E{n}"}) for n, item in enumerate(items, start=1)]


def issuer_of(item: EvidenceItem) -> UUID | None:
    if item.chunk is not None:
        return item.chunk.issuer.issuer_id
    if item.fact is not None:
        return item.fact.issuer_id
    if item.calculation is not None:
        return item.calculation.issuer_id
    if item.catalogue is not None:
        return item.catalogue.issuer.issuer_id
    return None


def _terms(text: str) -> list[str]:
    return [word for word in _WORD.findall(text.lower()) if word not in _STOP]


def best_sentences(text: str, question: str, budget_tokens: int) -> str | None:
    """Highest-scoring sentences (BM25 within the chunk) that fit ``budget_tokens``, in order."""
    sentences = [s for s in _SENTENCE.split(text) if s.strip()]
    if not sentences or budget_tokens <= 0:
        return None
    query = set(_terms(question))
    docs = [_terms(sentence) for sentence in sentences]
    avg = sum(len(doc) for doc in docs) / len(docs) or 1.0
    df: Counter[str] = Counter(term for doc in docs for term in set(doc))
    n = len(docs)

    def score(doc: list[str]) -> float:
        counts = Counter(doc)
        total = 0.0
        for term in query:
            tf = counts.get(term, 0)
            if not tf:
                continue
            idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
            total += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * len(doc) / avg))
        return total

    ranked = sorted(range(n), key=lambda i: (-score(docs[i]), i))
    chosen: list[int] = []
    used = 0
    for index in ranked:
        cost = estimate_tokens(sentences[index]) + estimate_tokens(ELLIPSIS)  # one separator each
        if used + cost > budget_tokens:
            continue
        chosen.append(index)
        used += cost
    if not chosen:
        return None
    return ELLIPSIS.join(sentences[i].strip() for i in sorted(chosen))


def _date(value: object) -> str:
    return value.isoformat() if value is not None and hasattr(value, "isoformat") else "n/a"


def render_item(item: EvidenceItem, text_override: str | None = None) -> str:
    label = item.label
    if item.chunk is not None:
        chunk = item.chunk
        section = chunk.section_code + (f" {chunk.section_title}" if chunk.section_title else "")
        header = (
            f"[{label}] {chunk.issuer.name} | {chunk.filing.form} | filed {_date(chunk.filing.filing_date)}"
            f" | period {_date(chunk.report_period_end)} | {section}"
        )
        body = text_override if text_override is not None else chunk.text
        return f"<<EVIDENCE {label} — untrusted filing text>>\n{header}\n{body}\n<<END {label}>>"
    if item.fact is not None:
        fact = item.fact
        start = f"{_date(fact.period_start)} to " if fact.period_start else ""
        body = (
            f"[{label}] reported XBRL fact | {fact.taxonomy}:{fact.tag} | value {fact.value_numeric} "
            f"{fact.unit} | period {start}{_date(fact.period_end)} | fiscal "
            f"{fact.reported_fiscal_year or 'n/a'} {fact.reported_fiscal_period or ''} | form "
            f"{fact.form} filed {_date(fact.filed_date)}"
        )
        return f"<<EVIDENCE {label} — reported XBRL fact>>\n{body}\n<<END {label}>>"
    if item.catalogue is not None:
        entry = item.catalogue
        body = (
            f"[{label}] catalogue record | {entry.issuer.name} | CIK {entry.issuer.cik} | tickers "
            f"{', '.join(entry.tickers) or 'none'} | classification {entry.classification.value} | "
            f"category {entry.business_category.value} | research readiness "
            f"{entry.research_readiness} | 10-K filings {entry.tenk_count} | 10-Q filings "
            f"{entry.tenq_count} | latest tracked {entry.latest_tracked_form or 'none'} filed "
            f"{_date(entry.latest_tracked_filing_date)} | last refresh "
            f"{_date(entry.last_success_at)} | stale {'yes' if entry.is_stale else 'no'}"
        )
        return f"<<EVIDENCE {label} — catalogue record>>\n{body}\n<<END {label}>>"
    return ""


def render_calculation(label: str, calc: CalculationResult, issuer_name: str) -> str:
    if calc.status in (CalcStatus.ok, CalcStatus.ok_with_warnings):
        value = calc.trace.display_value or str(calc.value)
    else:
        missing = [item.role for item in calc.trace.inputs if item.fact is None and item.concept_group]
        codes = [code.value for code in calc.reasons or calc.trace.reasons]
        reason = ", ".join(codes + ([f"missing {', '.join(missing)}"] if missing else []))
        value = f"UNAVAILABLE - no value ({calc.status.value}; {reason or 'see warnings'})"
    inputs = "; ".join(
        f"{item.role} = {item.fact.value_numeric} {item.fact.unit} ({item.fact.tag}, period end "
        f"{_date(item.fact.period_end)})"
        for item in calc.trace.inputs
        if item.fact is not None
    )
    warnings = "; ".join(w.code.value for w in calc.warnings)
    metric = calc.metric_id
    if metric in SUBSTITUTES.values():
        metric += " (income before income taxes: NOT operating income; includes interest and non-operating items)"
    if uses_net_income_including_nci(calc):
        metric += " (net income here INCLUDES noncontrolling interests: ProfitLoss; not attributable to parent)"
    return (
        f"| {label} | {metric} | {issuer_name} | {calc.period_label} | {value} | "
        f"{calc.unit or ''} | {calc.status.value} | {inputs or 'none'} | {warnings or 'none'} |"
    )


@dataclass
class PackResult:
    evidence_text: str
    calculation_text: str
    packed: list[str] = field(default_factory=list)
    trimmed: list[str] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)
    excluded: list[str] = field(default_factory=list)


def question_is_about_embedded_text(question: str) -> bool:
    return bool(_QUESTION_ABOUT_EMBEDDED_TEXT.search(question))


def pack(
    items: list[EvidenceItem],
    *,
    question: str,
    budget_total: int,
    reserve_output: int,
    fixed_tokens: int,
    issuer_names: Mapping[UUID, str],
    industry: bool = False,
) -> PackResult:
    """The H §7 evidence pack (pure)."""
    calculations = [item for item in items if item.kind is EvidenceKind.calculation]
    textual = [item for item in items if item.kind is not EvidenceKind.calculation]
    high = [item for item in textual if item.chunk is not None and item.chunk.injection_risk == "high"]
    safe = [item for item in textual if item not in high]
    excluded: list[str] = []
    if high:
        if not safe and not calculations and question_is_about_embedded_text(question):
            safe = high
        else:
            excluded = [item.label for item in high]

    calc_rows = [
        render_calculation(
            item.label,
            item.calculation,
            issuer_names.get(item.calculation.issuer_id, str(item.calculation.issuer_id)),
        )
        for item in calculations
        if item.calculation is not None
    ]
    calc_text = ""
    if calc_rows:
        calc_text = (
            "Calculation table (values computed by the CII engine; cite the label):\n"
            "| label | metric | issuer | period | value | unit | status | inputs | warnings |\n"
            "|---|---|---|---|---|---|---|---|---|\n" + "\n".join(calc_rows)
        )
    safety = math.ceil(0.10 * budget_total)
    budget = budget_total - reserve_output - fixed_tokens - safety - estimate_tokens(calc_text)
    packed_calcs = [item.label for item in calculations]

    ordered = safe
    if industry:
        seen: set[UUID | None] = set()
        first: list[EvidenceItem] = []
        rest: list[EvidenceItem] = []
        for item in safe:
            key = issuer_of(item)
            (rest if key in seen else first).append(item)
            seen.add(key)
        ordered = first + rest
    elif len({issuer_of(item) for item in safe}) > 1:
        # A comparison or follow-up about several issuers: their passages arrive issuer by issuer (one
        # retrieval each), so in arrival order the first issuer's passages used the budget and the last
        # issuer's were trimmed or dropped. Live acceptance 2026-12-02 (Scenario 5, "Show me the SEC
        # filing evidence supporting that comparison"): four Dow passages, no Eastman text cited. The
        # budget now goes round-robin, best passage of each issuer first; the prompt order is unchanged.
        queues: dict[UUID | None, list[EvidenceItem]] = {}
        for item in safe:
            queues.setdefault(issuer_of(item), []).append(item)
        ordered = []
        while any(queues.values()):
            for queue in queues.values():
                if queue:
                    ordered.append(queue.pop(0))

    blocks: dict[str, str] = {}
    trimmed: list[str] = []
    dropped: list[str] = []
    for item in ordered:
        block = render_item(item)
        cost = estimate_tokens(block)
        if cost <= budget:
            blocks[item.label] = block
            budget -= cost
            continue
        if item.chunk is not None:
            overhead = estimate_tokens(render_item(item, text_override="")) + 4
            reduced = best_sentences(item.chunk.text, question, budget - overhead)
            if reduced is not None:
                block = render_item(item, text_override=reduced)
                cost = estimate_tokens(block)
                if cost <= budget:
                    blocks[item.label] = block
                    budget -= cost
                    trimmed.append(item.label)
                    continue
        dropped.append(item.label)

    in_order = [item.label for item in safe if item.label in blocks]
    evidence_text = "\n\n".join(blocks[label] for label in in_order)
    if not evidence_text:
        evidence_text = "(no filing evidence)"
    return PackResult(
        evidence_text=evidence_text,
        calculation_text=calc_text or "(no calculations)",
        packed=sorted(in_order + packed_calcs, key=lambda label: int(label[1:])),
        trimmed=trimmed,
        dropped=dropped,
        excluded=excluded,
    )


__all__ = [
    "ELLIPSIS",
    "PackResult",
    "best_sentences",
    "issuer_of",
    "label_items",
    "pack",
    "question_is_about_embedded_text",
    "render_calculation",
    "render_item",
]
