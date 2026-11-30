"""``ArchiveSelection.to_resolution`` and probe classification (G §2.1 rows "Transient", "All failed")."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from cii.contracts.enums import ArchiveCikStatus, ArchiveProbeOutcome, ErrorCode
from cii.platform.clock import FixedClock
from cii.registry import api
from cii.registry.archive import (
    ArchiveProbeResult,
    plan_archive_candidates,
    probe_outcome,
    select_archive_cik,
)
from cii.registry.models import ArchiveUrlBuilder
from cii.sec.urls import EdgarUrls

CLOCK = FixedClock(datetime(2026, 11, 25, 12, 0, tzinfo=UTC))
ACCESSION = "0001193125-26-900001"
AGENT, DOW_CHEM = "0001193125", "0000029915"
HEADER_ID = UUID("00000000-0000-4000-8000-000000000123")


def _select(answer: ArchiveProbeResult) -> object:
    plan = plan_archive_candidates(AGENT, [DOW_CHEM])
    return select_archive_cik(ACCESSION, plan, lambda _cik: answer, clock=CLOCK)


@pytest.mark.parametrize(
    ("answer", "code"),
    [
        (ArchiveProbeResult(429), ErrorCode.SEC_HTTP_429),
        (ArchiveProbeResult(503), ErrorCode.SEC_HTTP_5XX),
        (ArchiveProbeResult(None, transient=True), ErrorCode.SEC_CONNECTION),
        (ArchiveProbeResult(None, transient=True, error_code=ErrorCode.SEC_CIRCUIT_OPEN),
         ErrorCode.SEC_CIRCUIT_OPEN),
        (ArchiveProbeResult(301), ErrorCode.SEC_CONNECTION),
    ],
)
def test_a_transient_probe_stays_unresolved_with_its_retryable_code(
    answer: ArchiveProbeResult, code: ErrorCode
) -> None:
    selection = _select(answer)
    assert selection.status == "retry"  # type: ignore[attr-defined]
    resolution = selection.to_resolution(  # type: ignore[attr-defined]
        header_artifact_id=None, retry_allowed=False
    )
    assert resolution.status is ArchiveCikStatus.unresolved and resolution.error_code is code
    assert [p.outcome for p in resolution.probes] == ["transient"]


@pytest.mark.parametrize(("retry_allowed", "status"),
                         [(True, ArchiveCikStatus.unresolved), (False, ArchiveCikStatus.failed)])
def test_all_rejected_is_unresolved_while_retry_is_allowed_and_failed_after(
    retry_allowed: bool, status: ArchiveCikStatus
) -> None:
    selection = _select(ArchiveProbeResult(404))
    resolution = selection.to_resolution(  # type: ignore[attr-defined]
        header_artifact_id=None, retry_allowed=retry_allowed
    )
    assert resolution.status is status
    assert resolution.error_code is ErrorCode.SEC_ARCHIVE_PATH_UNRESOLVED
    assert [p.cik for p in resolution.probes] == [DOW_CHEM, AGENT]


def test_no_candidates_means_no_probe_and_an_unresolved_path() -> None:
    plan = plan_archive_candidates("not-a-cik", [])
    selection = select_archive_cik(ACCESSION, plan, lambda _cik: pytest.fail("probed"),
                                   clock=CLOCK)
    resolution = selection.to_resolution(header_artifact_id=None, retry_allowed=False)
    assert resolution.status is ArchiveCikStatus.failed and resolution.probes == []


def test_a_verified_selection_needs_the_stored_header_artifact() -> None:
    selection = _select(ArchiveProbeResult(200, ACCESSION, (DOW_CHEM,)))
    with pytest.raises(ValidationError):
        selection.to_resolution(header_artifact_id=None, retry_allowed=True)  # type: ignore[attr-defined]
    resolution = selection.to_resolution(  # type: ignore[attr-defined]
        header_artifact_id=HEADER_ID, retry_allowed=True
    )
    assert resolution.status is ArchiveCikStatus.verified and resolution.archive_cik == DOW_CHEM
    assert resolution.submitter_is_filer is False and resolution.plan.selected is not None
    assert resolution.probes[0].at == CLOCK.now()


def test_probe_outcomes_match_the_contract_table() -> None:
    accepted = ArchiveProbeResult(200, ACCESSION, (DOW_CHEM,))
    assert probe_outcome(ACCESSION, DOW_CHEM, accepted) is ArchiveProbeOutcome.accepted
    assert probe_outcome(ACCESSION, AGENT, accepted) is ArchiveProbeOutcome.header_mismatch
    assert probe_outcome(ACCESSION, DOW_CHEM, ArchiveProbeResult(200)) is (
        ArchiveProbeOutcome.header_mismatch
    )
    assert probe_outcome(ACCESSION, DOW_CHEM, ArchiveProbeResult(410)) is (
        ArchiveProbeOutcome.not_found
    )
    assert probe_outcome(ACCESSION, DOW_CHEM, ArchiveProbeResult(400)) is (
        ArchiveProbeOutcome.transient
    )


def test_the_public_interface_re_exports_the_pure_selection_and_the_url_builder_fits() -> None:
    assert api.select_archive_cik is select_archive_cik
    assert api.plan_archive_candidates is plan_archive_candidates
    assert isinstance(EdgarUrls(), ArchiveUrlBuilder)
