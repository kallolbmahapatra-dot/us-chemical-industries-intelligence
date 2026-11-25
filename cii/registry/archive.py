"""Archive-CIK candidates and selection, rule ``archive_candidates@2.0.0`` (G §2.1; C-07).

Pure functions, ported from the executable reference model
``architecture-design/v0.9.3/reference/cii_ref/archive_cik.py`` and held to its tests
(``tests/acceptance/test_archive_cik_reference.py``, R-33):

``plan_archive_candidates(submitter_cik, linked_ciks, *, submitter_known_non_filer)``
    The ordered candidate plan as a pure function of the submitter CIK, the SET of linked CIKs and
    the known-non-filer flag. Values are normalised (strip, ASCII digits, 1-10 digits, > 0,
    zero-padded); invalid values are excluded as ``invalid_cik``, repeats as ``duplicate``, a
    known non-filer submitter as ``known_non_filer_submitter``; exclusions are sorted canonically.
    Order: the submitter if linked (``submitter_linked``), the other linked CIKs by INTEGER value
    (``catalogued_link``), the submitter last if unlinked (``submitter_unlinked_probe``).

``select_archive_cik(accession, plan, probe, *, clock, stored)``
    Probes candidates in plan order. HTTP 200 whose header names the accession and lists the
    candidate as a FILER is accepted; 404/410 (``not_found``) and any other 200
    (``header_mismatch``) are definitive rejections and the next candidate is probed; anything
    else (429, 5xx, timeout, connection, breaker open, other statuses) is ``transient`` and aborts
    the attempt without probing later candidates. A ``stored`` verified selection is returned
    unchanged without probing (idempotence).

Not done here: no HTTP (the caller's ``probe`` performs the request through ``SecClient``), no
persistence (``FilingRegistry.record_archive_resolution``), no business-day arithmetic for the
retryable/failed decision (the caller passes ``retry_allowed`` to ``to_resolution``).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from cii.contracts.enums import (
    ArchiveCandidateSource,
    ArchiveCikStatus,
    ArchiveProbeOutcome,
    ErrorCode,
)
from cii.contracts.filing import (
    ArchiveCandidate,
    ArchiveCandidatePlan,
    ArchiveCikResolution,
    ArchiveProbe,
)
from cii.contracts.sec_payloads import FilingDocumentList
from cii.platform.clock import Clock

RULE_VERSION: Literal["archive_candidates@2.0.0"] = "archive_candidates@2.0.0"
SELECTION_BASIS = "first_accepted_in_canonical_order"
_DEFINITIVE = frozenset({ArchiveProbeOutcome.not_found, ArchiveProbeOutcome.header_mismatch})

SelectionStatus = Literal["verified", "retry", "unresolved", "no_candidates"]


def normalize_candidate_cik(value: object) -> str | None:
    """The 10-digit zero-padded CIK, or ``None`` when ``value`` is not a valid CIK."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        text = str(value)
    elif isinstance(value, str):
        text = value.strip()
    else:
        return None
    if not text.isascii() or not text.isdigit() or not 1 <= len(text) <= 10:
        return None
    if int(text) == 0:
        return None
    return text.zfill(10)


def plan_archive_candidates(
    submitter_cik: object,
    linked_ciks: Iterable[object],
    *,
    submitter_known_non_filer: bool = False,
) -> ArchiveCandidatePlan:
    excluded: list[dict[str, str]] = []
    submitter = normalize_candidate_cik(submitter_cik)
    if submitter is None:
        excluded.append({"value": str(submitter_cik), "reason": "invalid_cik", "role": "submitter"})
    linked: set[str] = set()
    for raw in linked_ciks:
        cik = normalize_candidate_cik(raw)
        if cik is None:
            excluded.append({"value": str(raw), "reason": "invalid_cik", "role": "catalogued_link"})
        elif cik in linked:
            excluded.append({"value": cik, "reason": "duplicate", "role": "catalogued_link"})
        else:
            linked.add(cik)
    # canonical order, so provenance does not depend on input order either
    excluded.sort(key=lambda entry: (entry["role"], entry["reason"], entry["value"]))

    ordered: list[tuple[str, ArchiveCandidateSource]] = []
    if submitter is not None and submitter in linked:
        ordered.append((submitter, ArchiveCandidateSource.submitter_linked))
    others = sorted(linked - {submitter} if submitter else linked, key=int)
    ordered += [(cik, ArchiveCandidateSource.catalogued_link) for cik in others]
    if submitter is not None and submitter not in linked:
        if submitter_known_non_filer:
            excluded.append(
                {"value": submitter, "reason": "known_non_filer_submitter", "role": "submitter"}
            )
        else:
            ordered.append((submitter, ArchiveCandidateSource.submitter_unlinked_probe))
    return ArchiveCandidatePlan(
        rule_version=RULE_VERSION,
        submitter_cik=submitter,
        candidates=[
            ArchiveCandidate(ordinal=index + 1, cik=cik, source=source.value)
            for index, (cik, source) in enumerate(ordered)
        ],
        excluded=excluded,
    )


@dataclass(frozen=True)
class ArchiveProbeResult:
    """What one probe of ``{accession}-index-headers.html`` under a candidate CIK returned.

    ``http_status`` is ``None`` when no response arrived (timeout, connection error, open
    breaker); ``transient`` marks such failures explicitly. For a 200, ``header_accession`` and
    ``header_filer_ciks`` come from the parsed header (``from_header`` fills them and keeps the
    parse for persistence); ``error_code`` is the SEC error the probe raised, if any.
    """

    http_status: int | None
    header_accession: str | None = None
    header_filer_ciks: tuple[str, ...] = ()
    transient: bool = False
    error_code: ErrorCode | None = None
    header: FilingDocumentList | None = None

    @classmethod
    def from_header(cls, header: FilingDocumentList) -> ArchiveProbeResult:
        return cls(
            http_status=200,
            header_accession=header.accession_number,
            header_filer_ciks=tuple(filer.cik for filer in header.filers),
            header=header,
        )


def probe_outcome(accession: str, cik: str, probe: ArchiveProbeResult) -> ArchiveProbeOutcome:
    status = probe.http_status
    if probe.transient or status is None or status == 429 or status >= 500:
        return ArchiveProbeOutcome.transient
    if status in (404, 410):
        return ArchiveProbeOutcome.not_found
    if status == 200:
        if probe.header_accession == accession and cik in probe.header_filer_ciks:
            return ArchiveProbeOutcome.accepted
        return ArchiveProbeOutcome.header_mismatch
    return ArchiveProbeOutcome.transient  # any other status is never a definitive rejection


def _transient_code(probe: ArchiveProbeResult) -> ErrorCode:
    if probe.error_code is not None:
        return probe.error_code
    status = probe.http_status
    if status == 429:
        return ErrorCode.SEC_HTTP_429
    if status is not None and status >= 500:
        return ErrorCode.SEC_HTTP_5XX
    return ErrorCode.SEC_CONNECTION


@dataclass(frozen=True)
class ArchiveSelection:
    """Outcome of one selection attempt (reference ``Resolution``)."""

    status: SelectionStatus
    accession: str
    plan: ArchiveCandidatePlan
    probes: tuple[ArchiveProbe, ...] = ()
    archive_cik: str | None = None
    selected: ArchiveCandidate | None = None
    submitter_is_filer: bool | None = None
    error_code: ErrorCode | None = None
    header: FilingDocumentList | None = field(default=None, compare=False)

    @property
    def attempts(self) -> list[dict[str, Any]]:
        """The probes without their timestamps (what the selection is re-derived from)."""
        return [
            {
                "ordinal": probe.ordinal,
                "cik": probe.cik,
                "http_status": probe.http_status,
                "outcome": probe.outcome,
            }
            for probe in self.probes
        ]

    def provenance(self) -> dict[str, Any]:
        """Rule version, ordered candidates, exclusions, attempts and selection (G §2.1)."""
        selected = None
        if self.selected is not None:
            selected = {
                "cik": self.selected.cik,
                "ordinal": self.selected.ordinal,
                "source": self.selected.source,
                "basis": SELECTION_BASIS,
            }
        return {
            "rule_version": self.plan.rule_version,
            "candidates": [
                {"ordinal": c.ordinal, "cik": c.cik, "source": c.source}
                for c in self.plan.candidates
            ],
            "excluded": [dict(entry) for entry in self.plan.excluded],
            "attempts": self.attempts,
            "selected": selected,
            "status": self.status,
        }

    def to_resolution(
        self, *, header_artifact_id: UUID | None, retry_allowed: bool
    ) -> ArchiveCikResolution:
        """The ``ArchiveCikResolution`` contract for ``FilingRegistry.record_archive_resolution``.

        ``verified`` needs the artifact id of the stored header. ``retry`` stays ``unresolved``
        with the transient code. ``unresolved`` / ``no_candidates`` become ``unresolved`` while
        ``retry_allowed`` (filed within 2 business days, G §2.1) and ``failed`` otherwise, both
        with ``SEC_ARCHIVE_PATH_UNRESOLVED``.
        """
        submitter = self.accession[:10]
        if self.status == "verified":
            plan = self.plan.model_copy(update={"selected": self.selected})
            return ArchiveCikResolution(
                accession_number=self.accession,
                submitter_cik=submitter,
                status=ArchiveCikStatus.verified,
                archive_cik=self.archive_cik,
                submitter_is_filer=self.submitter_is_filer,
                header_artifact_id=header_artifact_id,
                plan=plan,
                probes=list(self.probes),
                error_code=None,
            )
        if self.status == "retry":
            status = ArchiveCikStatus.unresolved
        else:
            status = ArchiveCikStatus.unresolved if retry_allowed else ArchiveCikStatus.failed
        return ArchiveCikResolution(
            accession_number=self.accession,
            submitter_cik=submitter,
            status=status,
            archive_cik=None,
            submitter_is_filer=None,
            header_artifact_id=None,
            plan=self.plan,
            probes=list(self.probes),
            error_code=self.error_code,
        )


def select_archive_cik(
    accession: str,
    plan: ArchiveCandidatePlan,
    probe: Callable[[str], ArchiveProbeResult],
    *,
    clock: Clock,
    stored: ArchiveSelection | None = None,
) -> ArchiveSelection:
    if stored is not None and stored.status == "verified":
        return stored  # idempotent: never re-probed, never changed
    if not plan.candidates:
        return ArchiveSelection(
            status="no_candidates",
            accession=accession,
            plan=plan,
            error_code=ErrorCode.SEC_ARCHIVE_PATH_UNRESOLVED,
        )
    probes: list[ArchiveProbe] = []
    for candidate in plan.candidates:
        result = probe(candidate.cik)
        outcome = probe_outcome(accession, candidate.cik, result)
        at: datetime = clock.now()
        probes.append(
            ArchiveProbe(
                ordinal=candidate.ordinal,
                cik=candidate.cik,
                http_status=result.http_status,
                outcome=outcome.value,
                at=at,
            )
        )
        if outcome is ArchiveProbeOutcome.accepted:
            submitter = plan.submitter_cik
            return ArchiveSelection(
                status="verified",
                accession=accession,
                plan=plan.model_copy(update={"selected": candidate}),
                probes=tuple(probes),
                archive_cik=candidate.cik,
                selected=candidate,
                submitter_is_filer=(submitter in result.header_filer_ciks) if submitter else None,
                header=result.header,
            )
        if outcome is ArchiveProbeOutcome.transient:
            return ArchiveSelection(
                status="retry",
                accession=accession,
                plan=plan,
                probes=tuple(probes),
                error_code=_transient_code(result),
            )
        assert outcome in _DEFINITIVE
    return ArchiveSelection(
        status="unresolved",
        accession=accession,
        plan=plan,
        probes=tuple(probes),
        error_code=ErrorCode.SEC_ARCHIVE_PATH_UNRESOLVED,
    )


__all__ = [
    "RULE_VERSION",
    "SELECTION_BASIS",
    "ArchiveProbeResult",
    "ArchiveSelection",
    "normalize_candidate_cik",
    "plan_archive_candidates",
    "probe_outcome",
    "select_archive_cik",
]
