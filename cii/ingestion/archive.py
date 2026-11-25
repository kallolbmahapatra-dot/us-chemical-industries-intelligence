"""Archive-CIK resolution (G §2.1, rule ``archive_candidates@2.0.0``; C-07; SEC-U-08).

Contract implemented:

* A filing whose ``archive_cik_status`` is ``verified`` is returned as stored, never re-probed
  and never changed (idempotent).
* Candidates come from ``FilingRegistry.archive_candidates`` (a pure function of the submitter
  CIK, the SET of linked CIKs and the known-non-filer flag); they are probed strictly in order
  with ``SecClient.get_filing_document_list`` (the header page is the probe).
* Accept: HTTP 200, the header's accession equals the filing's and the candidate is a FILER.
  Definitive rejections continue with the next candidate: 404/410 (``not_found``) and a 200
  with another accession or without the candidate among the filers (``header_mismatch``).
  Anything else (429, 5xx, timeout, connection, open breaker, any other status or error) is
  ``transient``: the attempt stops WITHOUT probing later candidates and is retried as a whole.
* On acceptance the header page is registered as the ``filing_header`` original artifact and
  the resolution is persisted with ``FilingRegistry.record_archive_resolution``. A
  submissions-linked CIK missing from the header filers raises the warning event
  ``SEC_FILER_SET_MISMATCH``.
* All candidates rejected (or none): ``SEC_ARCHIVE_PATH_UNRESOLVED``; status ``unresolved``
  (retryable) while the filing is inside the dissemination window, else ``failed``.

Rebuilding a stored verified resolution needs the persisted probe list. ``FilingRegistry`` does
not expose it yet (contract candidate ``StoredArchiveResolutionReader``); without that reader
the resolution is rebuilt from recorded evidence only: the candidate plan, and the accepted
probe taken from the stored ``filing_header`` artifact's HTTP provenance (G §7.1: the accepted
probe IS the header artifact). Earlier rejected probes are then not listed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from cii.contracts.enums import (
    ArchiveCikStatus,
    ArtifactStatus,
    ArtifactType,
    ErrorCode,
    EventStage,
    EventType,
    FilingIssuerEvidence,
)
from cii.contracts.errors import CIIError, SecError
from cii.contracts.filing import (
    ArchiveCandidate,
    ArchiveCandidatePlan,
    ArchiveCikResolution,
    ArchiveProbe,
    Filing,
    SourceArtifact,
)
from cii.contracts.sec_payloads import FilingDocumentList, SecParsed
from cii.ingestion.errors import storage_error
from cii.ingestion.models import DisseminationWindow, StoredArchiveResolutionReader
from cii.platform.clock import Clock
from cii.platform.jobs.events import JobEvent, JobEventLog
from cii.registry.api import ArtifactRegistry, FilingRegistry
from cii.sec.api import SecClient, SecUrls

_UNUSABLE = frozenset(
    {
        ArtifactStatus.failed,
        ArtifactStatus.quarantined,
        ArtifactStatus.superseded,
        ArtifactStatus.deleted,
    }
)
ProbeOutcome = Literal["accepted", "not_found", "header_mismatch", "transient"]


@dataclass(frozen=True)
class ResolutionAttempt:
    resolution: ArchiveCikResolution
    header: FilingDocumentList | None  # the parsed header when this attempt accepted a probe
    header_artifact: SourceArtifact | None
    error: CIIError | None  # the transient error that aborted the attempt


def http_status_of(error: CIIError) -> int | None:
    value = error.details.get("http_status")
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return {
        ErrorCode.SEC_HTTP_404: 404,
        ErrorCode.SEC_HTTP_403: 403,
        ErrorCode.SEC_HTTP_429: 429,
    }.get(error.code)


def issuer_for(filing: Filing, cik: str | None) -> UUID | None:
    """The catalogued issuer an artifact of the filing is attributed to (deterministic)."""
    links = sorted(filing.linked_issuers, key=lambda link: link.cik)
    for link in links:
        if link.cik == cik:
            return link.issuer_id
    return links[0].issuer_id if links else None


def header_document_name(accession: str) -> str:
    return f"{accession}-index-headers.html"


class ArchiveResolver:
    def __init__(
        self,
        *,
        sec: SecClient,
        urls: SecUrls,
        filings: FilingRegistry,
        artifacts: ArtifactRegistry,
        events: JobEventLog,
        clock: Clock,
        dissemination: DisseminationWindow,
        stored_resolutions: StoredArchiveResolutionReader | None = None,
    ) -> None:
        self._sec = sec
        self._urls = urls
        self._filings = filings
        self._artifacts = artifacts
        self._events = events
        self._clock = clock
        self._dissemination = dissemination
        self._stored = stored_resolutions

    def resolve(self, filing_id: UUID) -> ResolutionAttempt:
        filing = self._filings.get_filing(filing_id)
        if filing.archive_cik_status is ArchiveCikStatus.verified:
            return ResolutionAttempt(self.stored(filing), None, None, None)
        plan = self._filings.archive_candidates(filing_id)
        self._event(
            filing,
            EventType.started,
            "Archive path resolution started.",
            candidates=len(plan.candidates),
        )
        probes: list[ArchiveProbe] = []
        for candidate in plan.candidates:
            at = self._clock.now()
            parsed: SecParsed[FilingDocumentList] | None = None
            error: CIIError | None = None
            try:
                parsed = self._sec.get_filing_document_list(candidate.cik, filing.accession_number)
            except CIIError as caught:
                error = caught
            outcome, http_status = self._classify(filing, candidate, parsed, error)
            probes.append(
                ArchiveProbe(
                    ordinal=candidate.ordinal,
                    cik=candidate.cik,
                    http_status=http_status,
                    outcome=outcome,
                    at=at,
                )
            )
            if outcome == "accepted" and parsed is not None:
                return self._accept(filing, plan, candidate, probes, parsed)
            if outcome == "transient":
                return self._abort(filing, plan, probes, error)
            code = (
                ErrorCode.SEC_HTTP_404
                if outcome == "not_found"
                else ErrorCode.SEC_ARCHIVE_HEADER_MISMATCH
            )
            self._event(
                filing,
                EventType.warning,
                "An archive path candidate was rejected.",
                error_code=code,
                retryable=False,
                candidate_ordinal=candidate.ordinal,
                outcome=outcome,
            )
        return self._unresolved(filing, plan, probes)

    # --- outcomes ----------------------------------------------------------------------------

    def _classify(
        self,
        filing: Filing,
        candidate: ArchiveCandidate,
        parsed: SecParsed[FilingDocumentList] | None,
        error: CIIError | None,
    ) -> tuple[ProbeOutcome, int | None]:
        if error is not None:
            status = http_status_of(error)
            if error.code is ErrorCode.SEC_HTTP_404 or status in (404, 410):
                return "not_found", status if status is not None else 404
            return "transient", status
        assert parsed is not None
        status = parsed.download.http_status
        if status != 200:
            return "transient", status
        header = parsed.parsed
        filers = {filer.cik for filer in header.filers}
        if header.accession_number == filing.accession_number and candidate.cik in filers:
            return "accepted", status
        return "header_mismatch", status

    def _accept(
        self,
        filing: Filing,
        plan: ArchiveCandidatePlan,
        candidate: ArchiveCandidate,
        probes: list[ArchiveProbe],
        parsed: SecParsed[FilingDocumentList],
    ) -> ResolutionAttempt:
        header = parsed.parsed
        artifact = self._artifacts.register_original(
            parsed.download,
            artifact_type=ArtifactType.filing_header,
            filing_id=filing.filing_id,
            issuer_id=issuer_for(filing, candidate.cik),
            document_name=header_document_name(filing.accession_number),
            sec_document_type=None,
        )
        self._events.record(
            JobEvent(
                stage=EventStage.store,
                event_type=EventType.succeeded,
                filing_id=filing.filing_id,
                artifact_id=artifact.artifact_id,
                message="The filing header was stored.",
                details={"artifact_type": ArtifactType.filing_header.value},
            )
        )
        filer_ciks = {filer.cik for filer in header.filers}
        resolution = ArchiveCikResolution(
            accession_number=filing.accession_number,
            submitter_cik=filing.submitter_cik,
            status=ArchiveCikStatus.verified,
            archive_cik=candidate.cik,
            submitter_is_filer=filing.submitter_cik in filer_ciks,
            header_artifact_id=artifact.artifact_id,
            plan=plan.model_copy(update={"selected": candidate}),
            probes=probes,
            error_code=None,
        )
        self._filings.record_archive_resolution(filing.filing_id, resolution, header)
        self._event(
            filing,
            EventType.succeeded,
            "The archive path was verified.",
            artifact_id=artifact.artifact_id,
            candidate_ordinal=candidate.ordinal,
            probes=len(probes),
        )
        for link in filing.linked_issuers:
            if link.evidence is not FilingIssuerEvidence.header and link.cik not in filer_ciks:
                self._event(
                    filing,
                    EventType.warning,
                    "A submissions-linked issuer is not a filer in the header.",
                    error_code=ErrorCode.SEC_FILER_SET_MISMATCH,
                    retryable=False,
                )
        return ResolutionAttempt(resolution, header, artifact, None)

    def _abort(
        self,
        filing: Filing,
        plan: ArchiveCandidatePlan,
        probes: list[ArchiveProbe],
        error: CIIError | None,
    ) -> ResolutionAttempt:
        cause = error or SecError(
            ErrorCode.SEC_HTTP_5XX,
            retryable=True,
            user_message="SEC returned an unexpected response; the request will be retried.",
            details={"component": "ingestion", "reason": "unexpected_status"},
        )
        resolution = ArchiveCikResolution(
            accession_number=filing.accession_number,
            submitter_cik=filing.submitter_cik,
            status=ArchiveCikStatus.unresolved,
            archive_cik=None,
            submitter_is_filer=None,
            header_artifact_id=None,
            plan=plan,
            probes=probes,
            error_code=cause.code,
        )
        self._filings.record_archive_resolution(filing.filing_id, resolution, None)
        self._event(
            filing,
            EventType.failed,
            "Archive path resolution stopped on a transient SEC error.",
            error_code=cause.code,
            retryable=True,
            probes=len(probes),
        )
        return ResolutionAttempt(resolution, None, None, cause)

    def _unresolved(
        self, filing: Filing, plan: ArchiveCandidatePlan, probes: list[ArchiveProbe]
    ) -> ResolutionAttempt:
        retryable = self._dissemination.still_disseminating(filing.filing_date, self._clock.now())
        resolution = ArchiveCikResolution(
            accession_number=filing.accession_number,
            submitter_cik=filing.submitter_cik,
            status=ArchiveCikStatus.unresolved if retryable else ArchiveCikStatus.failed,
            archive_cik=None,
            submitter_is_filer=None,
            header_artifact_id=None,
            plan=plan,
            probes=probes,
            error_code=ErrorCode.SEC_ARCHIVE_PATH_UNRESOLVED,
        )
        self._filings.record_archive_resolution(filing.filing_id, resolution, None)
        error = SecError(
            ErrorCode.SEC_ARCHIVE_PATH_UNRESOLVED,
            retryable=retryable,
            user_message="No SEC archive path could be verified for this filing.",
            details={"component": "ingestion", "probes": len(probes)},
        )
        self._event(
            filing,
            EventType.failed,
            "No archive path candidate was accepted.",
            error_code=error.code,
            retryable=retryable,
            probes=len(probes),
        )
        return ResolutionAttempt(resolution, None, None, error)

    # --- stored result ---------------------------------------------------------------------

    def stored(self, filing: Filing) -> ArchiveCikResolution:
        if self._stored is not None:
            found = self._stored.stored_archive_resolution(filing.filing_id)
            if found is not None:
                return found
        archive_cik = filing.archive_cik
        assert archive_cik is not None  # Filing validator: verified <=> archive_cik
        artifact = self.stored_header_artifact(filing)
        if artifact is None or artifact.http is None:
            raise storage_error(
                ErrorCode.STORE_NOT_FOUND,
                "The stored filing header of a verified filing was not found.",
                reason="header_artifact_missing",
            )
        plan = self._filings.archive_candidates(filing.filing_id)
        selected = next((c for c in plan.candidates if c.cik == archive_cik), None)
        return ArchiveCikResolution(
            accession_number=filing.accession_number,
            submitter_cik=filing.submitter_cik,
            status=ArchiveCikStatus.verified,
            archive_cik=archive_cik,
            submitter_is_filer=filing.submitter_is_filer,
            header_artifact_id=artifact.artifact_id,
            plan=plan.model_copy(update={"selected": selected}),
            probes=[
                ArchiveProbe(
                    ordinal=selected.ordinal if selected else 1,
                    cik=archive_cik,
                    http_status=artifact.http.http_status,
                    outcome="accepted",
                    at=artifact.http.retrieved_at,
                )
            ],
            error_code=None,
        )

    def stored_header_artifact(self, filing: Filing) -> SourceArtifact | None:
        if filing.archive_cik is None:
            return None
        url = self._urls.filing_index_headers(filing.archive_cik, filing.accession_number)
        matches = [
            artifact
            for artifact in self._artifacts.find(
                filing_id=filing.filing_id, artifact_type=ArtifactType.filing_header
            )
            if artifact.http is not None
            and artifact.http.sec_source_url == url
            and artifact.status not in _UNUSABLE
        ]
        return max(matches, key=lambda a: a.revision) if matches else None

    def _event(
        self,
        filing: Filing,
        event_type: EventType,
        message: str,
        *,
        error_code: ErrorCode | None = None,
        retryable: bool | None = None,
        artifact_id: UUID | None = None,
        **details: int | str,
    ) -> None:
        self._events.record(
            JobEvent(
                stage=EventStage.fetch,
                event_type=event_type,
                filing_id=filing.filing_id,
                artifact_id=artifact_id,
                error_code=error_code,
                retryable=retryable,
                message=message,
                details={"step": "archive_resolution", **details},
            )
        )


__all__ = [
    "ArchiveResolver",
    "ResolutionAttempt",
    "header_document_name",
    "http_status_of",
    "issuer_for",
]
