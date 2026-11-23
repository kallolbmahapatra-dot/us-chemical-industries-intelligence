"""Reference model of archive-CIK candidate ordering and selection (C-07, package 0.9.3).

Normative source: G §2.1 and specs/sec_access_policy.v1.1.yaml -> archive_resolution.

Determinism contract (asserted by tests/test_archive_cik.py):
* The candidate list is a pure function of (submitter_cik, set of linked catalogued CIKs,
  known non-filer submitter flag). Input order, duplicates and zero-padding never change it.
* Catalogued candidates are ordered by the INTEGER value of the CIK, computed in the application
  — never by database row order and never by a collation-dependent string sort.
* The selected archive CIK is the first candidate in that order whose probe is ACCEPTED, and only
  after every earlier candidate was DEFINITIVELY rejected (404/410 or header mismatch). A transient
  failure (429, 5xx, timeout, connection, breaker open) aborts the attempt as retryable; the next
  candidate is never probed in that attempt, so a network fluke cannot change the selection.
* A candidate is accepted only if it appears as a FILER of the header, so a submitting filing
  agent can never become the archive CIK and is never linked as an issuer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Iterable

RULE_VERSION = "archive_candidates@2.0.0"
DEFINITIVE_REJECTIONS = {"not_found", "header_mismatch"}
TRANSIENT = {"transient"}


def normalize_cik(value: object) -> str | None:
    """Return the 10-digit zero-padded CIK, or None when the value is not a valid CIK."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        s = str(value)
    elif isinstance(value, str):
        s = value.strip()
    else:
        return None
    if not s.isascii() or not s.isdigit() or not (1 <= len(s) <= 10):
        return None
    if int(s) == 0:
        return None
    return s.zfill(10)


@dataclass(frozen=True)
class Candidate:
    ordinal: int
    cik: str
    source: str     # submitter_linked | catalogued_link | submitter_unlinked_probe


@dataclass
class CandidatePlan:
    rule_version: str
    submitter_cik: str | None
    candidates: list[Candidate]
    excluded: list[dict]


@dataclass(frozen=True)
class Probe:
    http_status: int | None
    header_accession: str | None = None
    header_filer_ciks: tuple[str, ...] = ()
    transient: bool = False


@dataclass
class Resolution:
    status: str                         # verified | retry | unresolved | no_candidates
    archive_cik: str | None
    selected: Candidate | None
    plan: CandidatePlan
    attempts: list[dict] = field(default_factory=list)
    submitter_is_filer: bool | None = None

    def provenance(self) -> dict:
        """Shape of filing.archive_resolution (E §3.4): stored with the selected candidate."""
        return {
            "rule_version": self.plan.rule_version,
            "candidates": [{"ordinal": c.ordinal, "cik": c.cik, "source": c.source} for c in self.plan.candidates],
            "excluded": self.plan.excluded,
            "attempts": self.attempts,
            "selected": None if self.selected is None else {
                "cik": self.selected.cik, "ordinal": self.selected.ordinal, "source": self.selected.source,
                "basis": "first_accepted_in_canonical_order"},
            "status": self.status,
        }


def order_archive_candidates(submitter_cik: object, linked_ciks: Iterable[object], *,
                             submitter_known_non_filer: bool = False) -> CandidatePlan:
    excluded: list[dict] = []
    sub = normalize_cik(submitter_cik)
    if sub is None:
        excluded.append({"value": str(submitter_cik), "reason": "invalid_cik", "role": "submitter"})
    linked: set[str] = set()
    for raw in linked_ciks:
        cik = normalize_cik(raw)
        if cik is None:
            excluded.append({"value": str(raw), "reason": "invalid_cik", "role": "catalogued_link"})
        elif cik in linked:
            excluded.append({"value": cik, "reason": "duplicate", "role": "catalogued_link"})
        else:
            linked.add(cik)
    # Excluded entries are reported in a canonical order so that provenance is also input-order independent.
    excluded.sort(key=lambda e: (e["role"], e["reason"], e["value"]))

    ordered: list[tuple[str, str]] = []
    if sub is not None and sub in linked:
        ordered.append((sub, "submitter_linked"))
    ordered += [(c, "catalogued_link") for c in sorted(linked - {sub}, key=int)]
    if sub is not None and sub not in linked:
        if submitter_known_non_filer:
            excluded.append({"value": sub, "reason": "known_non_filer_submitter", "role": "submitter"})
        else:
            ordered.append((sub, "submitter_unlinked_probe"))
    return CandidatePlan(RULE_VERSION, sub, [Candidate(i + 1, c, s) for i, (c, s) in enumerate(ordered)], excluded)


def _outcome(accession: str, cik: str, p: Probe) -> str:
    if p.transient or p.http_status in (429,) or (p.http_status is not None and p.http_status >= 500) or p.http_status is None:
        return "transient"
    if p.http_status in (404, 410):
        return "not_found"
    if p.http_status == 200:
        if p.header_accession == accession and cik in p.header_filer_ciks:
            return "accepted"
        return "header_mismatch"
    return "transient"  # any other status: never treated as a definitive rejection


def resolve_archive_cik(accession: str, plan: CandidatePlan, probe: Callable[[str], Probe], *,
                        stored: Resolution | None = None) -> Resolution:
    if stored is not None and stored.status == "verified":
        return stored                                   # idempotent: never re-probed, never changed
    if not plan.candidates:
        return Resolution("no_candidates", None, None, plan)
    attempts: list[dict] = []
    for c in plan.candidates:
        p = probe(c.cik)
        outcome = _outcome(accession, c.cik, p)
        attempts.append({"ordinal": c.ordinal, "cik": c.cik, "http_status": p.http_status, "outcome": outcome})
        if outcome == "accepted":
            sub_filer = plan.submitter_cik in p.header_filer_ciks if plan.submitter_cik else None
            return Resolution("verified", c.cik, c, plan, attempts, sub_filer)
        if outcome == "transient":
            return Resolution("retry", None, None, plan, attempts)
        assert outcome in DEFINITIVE_REJECTIONS
    return Resolution("unresolved", None, None, plan, attempts)
