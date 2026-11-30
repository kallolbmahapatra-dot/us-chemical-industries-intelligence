"""Research-context ordering (ADR-0017 D-04) and selection rules.

This is *presentation-side planning*: it shows the visitor, before they ask, which issuers a question will cover.
The backend applies the same rule when it runs the query and reports the outcome in ``ResearchAnswer.context``;
the answer's context is authoritative, this preview is not.

D-04, when more than ``cap`` research-ready issuers qualify:

1. user-selected issuers first, **in the order the user selected them**;
2. remaining eligible issuers by most recent qualifying filing date (newest first);
3. ties by CIK ascending.

An issuer without a qualifying filing date sorts after every dated issuer. At most ``cap`` (12) research-ready
issuers are in a research context. The UI demo's former "Tier A / date / name" fallback is not used (D-04).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from api_contract.models import AvailabilityTier, Classification, IssuerSummary

DEFAULT_CAP = 12
Scope = Literal["selected", "industry"]


@dataclass(frozen=True)
class ContextPlan:
    cap: int
    scope: Scope
    effective: tuple[str, ...]  # CIKs the question will cover, in the order applied
    user_selected: tuple[str, ...]  # of ``effective``, the ones the visitor chose
    added_by_recency: tuple[str, ...]  # of ``effective``, the ones added to fill the cap
    not_research_ready: tuple[str, ...] = field(default_factory=tuple)  # selected but left out
    over_cap: tuple[str, ...] = field(default_factory=tuple)  # selected research-ready but beyond the cap

    @property
    def is_empty(self) -> bool:
        return not self.effective


def _recency_key(issuer: IssuerSummary) -> tuple[int, int, str]:
    d: date | None = issuer.latest_qualifying_filing_date
    # Newest first: negate the ordinal. Undated issuers sort last. Then CIK ascending.
    return (0, -d.toordinal(), issuer.cik) if d else (1, 0, issuer.cik)


def order_by_recency(issuers: Iterable[IssuerSummary]) -> list[IssuerSummary]:
    """Rule 2 and 3: most recent qualifying filing date first, CIK ascending on ties."""
    return sorted(issuers, key=_recency_key)


def plan_research_context(
    selected: Sequence[str],
    catalogue: Iterable[IssuerSummary],
    *,
    scope: Scope = "selected",
    cap: int = DEFAULT_CAP,
) -> ContextPlan:
    by_cik = {i.cik: i for i in catalogue}
    seen: set[str] = set()
    ordered_selected = [c for c in selected if not (c in seen or seen.add(c))]

    ready_selected: list[str] = []
    not_ready: list[str] = []
    for cik in ordered_selected:
        issuer = by_cik.get(cik)
        if issuer is not None and issuer.research_ready:
            ready_selected.append(cik)
        else:
            not_ready.append(cik)

    kept = ready_selected[:cap]
    over = ready_selected[cap:]
    added: list[str] = []
    if scope == "industry" and len(kept) < cap:
        taken = set(ordered_selected)
        pool = order_by_recency(i for i in by_cik.values() if i.research_ready and i.cik not in taken)
        added = [i.cik for i in pool[: cap - len(kept)]]
    return ContextPlan(
        cap=cap,
        scope=scope,
        effective=tuple(kept + added),
        user_selected=tuple(kept),
        added_by_recency=tuple(added),
        not_research_ready=tuple(not_ready),
        over_cap=tuple(over),
    )


# ------------------------------------------------------------------------------------------ selection
def not_selectable_reason(issuer: IssuerSummary) -> str | None:
    """Why an issuer cannot be added to a research selection (None when it can). Spec §5.1."""
    if issuer.classification == Classification.REVIEW_REQUIRED:
        return "Classification is under review; not offered for research until reviewed."
    if issuer.availability_tier == AvailabilityTier.C:
        return "Source data is unavailable (tier C); not offered for research."
    return None


def toggle(selection: Sequence[str], cik: str, *, cap: int = DEFAULT_CAP) -> tuple[list[str], str | None]:
    """Add ``cik`` at the end (preserving order) or remove it. Returns the new list and a user message when the
    change was refused because the cap is reached."""
    current = list(selection)
    if cik in current:
        current.remove(cik)
        return current, None
    if len(current) >= cap:
        return current, f"You can select at most {cap} issuers."
    current.append(cik)
    return current, None


def apply_selection(previous: Sequence[str], desired: Sequence[str], *, cap: int = DEFAULT_CAP) -> list[str]:
    """Merge a widget's new value into the selection while preserving selection order: issuers still present keep
    their position, newly added ones append in the order given, removed ones drop out, the cap is enforced."""
    desired_set = list(dict.fromkeys(desired))
    kept = [c for c in previous if c in desired_set]
    new = [c for c in desired_set if c not in kept]
    return (kept + new)[:cap]
