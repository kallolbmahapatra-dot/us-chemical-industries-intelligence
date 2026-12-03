"""Classifies every statement of a research answer by the evidence that actually supports it.

The backend labels each block (``fact``, ``calculation``, ``interpretation``, ``missing_evidence``,
``contradiction``). The UI does not simply trust the label: a statement is shown as a *filing fact* only when at
least one resolvable, non-failed citation backs it. Otherwise it is demoted to ``unverified`` and says so, so an
unsupported statement can never look like a verified fact.

Rules (pure, deterministic, covered by tests):

* ``fact`` — needs >= 1 cited label that exists in ``answer.citations`` with validation != ``failed``.
  All cited labels failed or unknown -> ``unverified``. Any cited label ``weak_support`` -> flagged ``weak``.
* ``calculation`` — needs its ``calculation_id`` to resolve to a ``CalculationResult`` that is computed
  (``ok`` / ``ok_with_warnings``) with >= 1 input. Otherwise ``unverified``. A statement citing several
  calculations (``calculation_ids``, contract 1.3.0: "Dow's revenue was ... and Eastman's ...") needs EVERY
  one of them to resolve and be computed; one missing or not computed -> ``unverified``.
* ``interpretation`` — always model-generated; never presented as a fact. Citations are shown as context only.
* ``missing_evidence`` / ``contradiction`` — shown as such; a contradiction needs >= 2 citations to be shown as a
  verified contradiction, else it is shown with a note that its sources are incomplete.
* A block that repeats an earlier one exactly (same kind, same words, same citations and calculations) is
  shown and counted once, so the counts are the number of distinct statements displayed (2026-12-02).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from api_contract.models import AnswerBlock, CalculationResult, Citation, ResearchAnswer

Effective = Literal["fact", "calculation", "interpretation", "missing_evidence", "contradiction", "unverified"]


@dataclass(frozen=True)
class AuditedBlock:
    block: AnswerBlock
    effective: Effective
    citations: tuple[Citation, ...] = ()
    calculation: CalculationResult | None = None
    weak: bool = False
    notes: tuple[str, ...] = field(default_factory=tuple)
    # every calculation a verified statement rests on (one per issuer or metric it compares)
    calculations: tuple[CalculationResult, ...] = ()


@dataclass(frozen=True)
class AuditedAnswer:
    blocks: tuple[AuditedBlock, ...]
    counts: dict[str, int]
    unresolved_labels: tuple[str, ...]

    @property
    def has_unverified(self) -> bool:
        return self.counts.get("unverified", 0) > 0


def audit_answer(answer: ResearchAnswer) -> AuditedAnswer:
    by_label = {c.label: c for c in answer.citations}
    calcs = {c.calculation_id: c for c in answer.calculations}
    audited: list[AuditedBlock] = []
    unresolved: list[str] = []
    seen: set[tuple[object, ...]] = set()
    for block in answer.blocks:
        identity = (
            block.kind,
            " ".join(block.text.split()).casefold(),
            tuple(block.citation_labels),
            block.calculation_id,
            tuple(block.calculation_ids),
        )
        if identity in seen:
            continue
        seen.add(identity)
        cites = tuple(by_label[label] for label in block.citation_labels if label in by_label)
        unresolved += [label for label in block.citation_labels if label not in by_label]
        notes: list[str] = []
        effective: Effective
        weak = False
        calc: CalculationResult | None = None
        resolved: tuple[CalculationResult, ...] = ()
        if block.kind == "fact":
            usable = [c for c in cites if c.validation != "failed"]
            if not usable:
                effective = "unverified"
                notes.append("No supporting citation passed validation, so this is not shown as a filing fact.")
            else:
                effective = "fact"
                weak = any(c.validation == "weak_support" for c in usable)
                if weak:
                    notes.append("At least one supporting excerpt is only weakly matched to the statement.")
        elif block.kind == "calculation":
            ids = [block.calculation_id] if block.calculation_id else list(dict.fromkeys(block.calculation_ids))
            found = [calcs.get(cid) for cid in ids]
            if not ids or any(c is None or c.status not in ("ok", "ok_with_warnings") or not c.inputs for c in found):
                effective = "unverified"
                notes.append("The calculation behind this statement is missing or could not be computed.")
            else:
                effective = "calculation"
                resolved = tuple(c for c in found if c is not None)
                calc = resolved[0]
        elif block.kind == "interpretation":
            effective = "interpretation"
        elif block.kind == "contradiction":
            effective = "contradiction"
            if len(cites) < 2:
                notes.append("Fewer than two sources are cited for this contradiction; treat it as unconfirmed.")
        else:
            effective = "missing_evidence"
        audited.append(AuditedBlock(block, effective, cites, calc, weak, tuple(notes), resolved))
    counts: dict[str, int] = {}
    for item in audited:
        counts[item.effective] = counts.get(item.effective, 0) + 1
    return AuditedAnswer(tuple(audited), counts, tuple(dict.fromkeys(unresolved)))
