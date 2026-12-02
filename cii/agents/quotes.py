"""Filing passages that state a calculation's figures, for "show me the evidence" questions (6.3).

Live acceptance 2026-12-02, Scenario 5 turn 5 ("Show me the SEC filing evidence supporting that
comparison"): passages from both companies were retrieved, but the model cited only the XBRL calculations,
so the answer showed no filing text at all. The figures a calculation uses are stated in the filing
itself (the income statement, the MD&A discussion of results), so the passage that states them is the
best evidence for it, and it can be found deterministically:

* ``figures_in_filing_format`` writes a calculation's USD inputs the way a 10-K writes them, in millions
  with thousands separators ("39,968" for 39,968,000,000), the sign dropped ("(2,511)" in a filing);
* ``evidence_query`` adds those figures to the evidence search of the same issuer (BM25 then ranks the
  passages that state them);
* ``best_quote`` picks, among an issuer's retrieved passages, the sentence or table row that states the
  most of those figures; without any figure it accepts only a passage that shares the metric's words.

The quote is verbatim (a table row keeps its cells), at most ``QUOTE_MAX`` characters with an ellipsis
where it was cut, and is cited and checked by the citation validator like any sentence. When no passage
qualifies the answer says so; nothing is ever inferred.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from cii.contracts.calc import CalculationResult
from cii.contracts.retrieval import EvidenceItem

QUOTE_MAX = 280
_MILLION = Decimal(1_000_000)
_MIN_TERM_OVERLAP = 0.2
_UNIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\"'])|\n+")
_WORD = re.compile(r"[a-z]{3,}")
_STOP = frozenset({"the", "and", "for", "with", "from", "that", "this", "were", "was", "are", "its", "per"})


def figures_in_filing_format(calculations: Iterable[CalculationResult], issuer_id: UUID) -> list[str]:
    """The issuer's USD calculation inputs (and USD outputs) in millions, as a filing prints them."""
    out: list[str] = []
    for calc in calculations:
        if calc.issuer_id != issuer_id:
            continue
        values = [item.fact.value_numeric for item in calc.trace.inputs if item.fact is not None and item.fact.unit == "USD"]
        if calc.value is not None and (calc.unit or "").upper() == "USD":
            values.append(calc.value)
        for value in values:
            millions = (abs(value) / _MILLION).quantize(Decimal(1), rounding=ROUND_HALF_UP)
            if millions < 1:
                continue
            text = f"{millions:,f}"
            if text not in out:
                out.append(text)
    return out


def evidence_query(query_text: str, figures: Sequence[str], *, limit: int = 300) -> str:
    """``query_text`` with the figures the passages should state (bounded to the request limit)."""
    out = query_text
    for figure in figures:
        candidate = f"{out} {figure}"
        if len(candidate) > limit:
            break
        out = candidate
    return out


@dataclass(frozen=True, slots=True)
class Quote:
    item: EvidenceItem
    text: str
    figures: tuple[str, ...]  # the calculation figures the quote states


def _units(text: str) -> list[str]:
    units: list[str] = []
    for piece in _UNIT.split(text):
        piece = " ".join(piece.split())
        if len(piece) >= 12:
            units.append(piece)
    return units


def _states(unit: str, figure: str) -> bool:
    return re.search(rf"(?<![0-9.,]){re.escape(figure)}(?![0-9]|,[0-9])", unit) is not None


def _overlap(unit: str, terms: str) -> float:
    a = {w for w in _WORD.findall(unit.lower()) if w not in _STOP}
    b = {w for w in _WORD.findall(terms.lower()) if w not in _STOP}
    return len(a & b) / len(b) if b else 0.0


def _clip(unit: str, figures: Sequence[str]) -> str:
    if len(unit) <= QUOTE_MAX:
        return unit
    first = min((unit.find(f) for f in figures if f in unit), default=0)
    start = max(0, first - QUOTE_MAX // 3)
    cut = unit[start : start + QUOTE_MAX - 2]
    if start > 0:
        cut = "…" + cut[cut.find(" ") + 1 :] if " " in cut else "…" + cut
    if start + QUOTE_MAX - 2 < len(unit):
        cut = cut[: cut.rfind(" ")] + "…" if " " in cut else cut + "…"
    return cut


def supports_figures(text: str, figures: Sequence[str], terms: str) -> bool:
    """Whether ``text`` states one of ``figures`` or shares the metric's words (an evidence sentence)."""
    return any(_states(text, figure) for figure in figures) or _overlap(text, terms) >= _MIN_TERM_OVERLAP


def best_quote(items: Sequence[EvidenceItem], figures: Sequence[str], terms: str) -> Quote | None:
    """The sentence or table row of ``items`` that best states ``figures`` (else ``None``)."""
    best: tuple[int, float, int, Quote] | None = None
    for rank, item in enumerate(items):
        if item.chunk is None:
            continue
        for unit in _units(item.chunk.text):
            stated = tuple(f for f in figures if _states(unit, f))
            overlap = _overlap(unit, terms)
            if not stated and overlap < _MIN_TERM_OVERLAP:
                continue
            key = (len(stated), overlap, -rank)
            if best is None or key > best[:3]:
                best = (*key, Quote(item=item, text=_clip(unit, stated), figures=stated))
    return best[3] if best is not None else None


__all__ = ["QUOTE_MAX", "Quote", "best_quote", "evidence_query", "figures_in_filing_format", "supports_figures"]
