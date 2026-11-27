"""Bulk ``submissions.zip`` discovery (ADR-0006 step 1; G §4.1-§4.6, §4.11; D-7).

The in-memory world of ``support.py`` with a scripted census ZIP (``FakeSecClient.bulk_zip``) and,
for the HTTP failure matrix, the real ``HttpSecClient`` over ``httpx.MockTransport``. Every CIK,
name and filing is synthetic.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import yaml

from cii.catalogue.discovery import (
    BULK_SOURCE,
    DOMICILE_CODE_NOT_IN_US_REFERENCE,
    DOMICILE_US_STATE,
    DOMICILE_US_TERRITORY,
    RuleBasedDiscoveryService,
    candidate_set_digest,
)
from cii.catalogue.rules import DEFAULT_ELIGIBILITY_RULES_PATH, eligibility_rules_from_mapping
from cii.contracts.enums import (
    ArtifactType,
    BusinessCategory,
    DecisionBasis,
    DiscoveryPresence,
    DiscoverySourceKind,
    ErrorCode,
    ExchangeListingStatus,
    IndustryClassification,
    RunLifecycleStatus,
    SecReportingStatus,
)
from cii.contracts.errors import CIIError, SecError
from cii.contracts.ids import issuer_id_for
from cii.contracts.issuer import DiscoverySource, EvidenceRef, ManualDecisionCommand
from tests.fakes.bulk_zip import BulkZipBuilder, periodic_filings, scik, standard_census
from tests.fakes.catalogue import BULK_URL, submissions_doc
from tests.fakes.sec import FakeSecServer, make_sec_client, ok, status
from tests.unit.catalogue.support import AVAILABILITY_RULES, World, make_world

BULK = DiscoverySource(kind=DiscoverySourceKind.bulk_submissions_zip)
BULK_PATH = "/Archives/edgar/daily-index/bulkdata/submissions.zip"


def _world(builder: BulkZipBuilder | None = None, **kwargs: Any) -> World:
    world = make_world(**kwargs)
    world.sec.bulk_zip = (builder or standard_census()).build()
    return world


def _state(world: World) -> dict[str, Any]:
    """The catalogue tables without run ids (they differ between two runs by design)."""
    issuers = {
        i.cik: replace(i, last_seen_run_id=None, first_discovery_run_id=None)
        for i in world.repo.list_issuers()
    }
    return {
        "issuers": issuers,
        "aliases": {cik: world.repo.list_aliases(i.issuer_id) for cik, i in issuers.items()},
        "tickers": {
            cik: world.repo.list_ticker_observations(i.issuer_id) for cik, i in issuers.items()
        },
        "sics": {
            cik: [
                replace(s, last_run_id=None, first_run_id=None)
                for s in world.repo.list_sic_observations(i.issuer_id)
            ]
            for cik, i in issuers.items()
        },
        "decisions": {
            cik: len(world.repo.list_decisions(i.issuer_id)) for cik, i in issuers.items()
        },
        # Originals only: every run also registers its own candidate manifest (per-run audit).
        "extracts": sorted(
            a.artifact_id
            for a in world.artifacts.artifacts.values()
            if a.artifact_type is ArtifactType.bulk_candidate_extract
        ),
    }


# --- a stored run --------------------------------------------------------------------------------


def test_a_bulk_run_stores_only_candidates_with_their_extracts() -> None:
    world = _world()
    outcome = world.discovery.run_bulk_census()
    summary = outcome.summary
    assert summary.status is RunLifecycleStatus.succeeded
    assert summary.source_kind is DiscoverySourceKind.bulk_submissions_zip
    stored = {i.cik for i in world.repo.list_issuers()}
    assert stored == {scik(n) for n in (1, 2, 3, 7, 8, 9, 10)}
    assert scik(4) not in stored and scik(5) not in stored and scik(6) not in stored
    extracts = [
        a for a in world.artifacts.artifacts.values()
        if a.artifact_type is ArtifactType.bulk_candidate_extract
    ]
    assert len(extracts) == 7
    for artifact in extracts:
        assert artifact.http is not None and artifact.http.sec_source_url == BULK_URL
        assert artifact.http.etag == '"synthetic-etag"'
        assert artifact.http.content_type == "application/json"
        owner = world.repo.get_issuer(artifact.issuer_id)  # type: ignore[arg-type]
        assert owner is not None and artifact.document_name == f"CIK{owner.cik}.json"
    resins = world.repo.get_issuer(issuer_id_for(scik(1)))
    assert resins is not None and resins.latest_submissions_artifact_id in world.artifacts.artifacts
    raw = world.artifacts.original_bytes[resins.latest_submissions_artifact_id]
    assert json.loads(raw)["name"] == "Synthetic Resins Inc"


def test_observations_are_recorded_with_the_bulk_source() -> None:
    world = _world()
    world.discovery.run_bulk_census()
    issuer_id = issuer_id_for(scik(2))
    assert {a.source for a in world.repo.list_aliases(issuer_id)} == {BULK_SOURCE}
    tickers = world.repo.list_ticker_observations(issuer_id)
    assert {(t.ticker, t.exchange, t.source) for t in tickers} == {
        ("SYCO", "NYSE", BULK_SOURCE),
        ("SYCP", "NYSE", BULK_SOURCE),
    }
    (sic,) = world.repo.list_sic_observations(issuer_id)
    assert (sic.sic, sic.source, sic.is_current) == ("2851", BULK_SOURCE, True)


def test_the_run_record_keeps_provenance_counts_and_reconciliation() -> None:
    world = _world()
    outcome = world.discovery.run_bulk_census()
    run = world.repo.get_discovery_run(outcome.summary.run_id)
    assert run is not None and run.status is RunLifecycleStatus.succeeded
    meta = run.source_metadata
    assert meta["url"] == BULK_URL and meta["http_status"] == 200
    assert meta["sha256"] == outcome.source_metadata["sha256"]
    assert meta["byte_size"] == len(world.sec.bulk_zip)  # type: ignore[arg-type]
    assert meta["last_modified"] == "Wed, 25 Nov 2026 08:00:00 GMT"
    assert meta["entry_naming_a24"] == "verified"
    assert all(check["holds"] for check in meta["reconciliation"])
    counts = run.counts
    assert counts["scanned"] == counts["records_examined"] == 10
    assert counts["candidates"] == counts["new"] == 7
    assert counts["unique_valid_ciks"] == counts["records_valid"] == 10
    assert counts["excluded_by_sic"] == {"2834": 1, "6022": 1, "none": 1}
    assert counts["sic_buckets"]["hard_excluded"] == 1
    assert counts["hard_excluded_listed"] == 1
    assert counts["reconciliation_failures"] == 0
    assert run.discovery_config["observation_source"] == BULK_SOURCE
    assert run.discovery_config["zip_limits"]["max_compression_ratio"] == 200


def test_the_candidate_manifest_lists_every_candidate_and_its_extract() -> None:
    world = _world()
    outcome = world.discovery.run_bulk_census()
    manifest_id = outcome.summary.candidate_manifest_artifact_id
    assert manifest_id is not None
    payload = json.loads(world.artifacts.derived_bytes[manifest_id])
    assert payload["source"] == BULK_SOURCE and payload["archive_url"] == BULK_URL
    assert payload["candidate_set_sha256"] == outcome.candidate_set_sha256
    listed = {c["cik"]: c for c in payload["candidates"]}
    assert set(listed) == {c.cik for c in outcome.candidates}
    for candidate in outcome.candidates:
        assert listed[candidate.cik]["artifact_id"] == str(candidate.artifact_id)
        assert listed[candidate.cik]["entry_sha256"] == candidate.entry_sha256
    assert outcome.candidate_set_sha256 == candidate_set_digest(
        (c["cik"], c["entry_sha256"]) for c in payload["candidates"]
    )


def test_the_staged_zip_is_deleted_after_the_run(tmp_path: Path) -> None:
    world = make_world()
    world.sec.bulk_zip = standard_census().build()
    discovery = _service(world, staging=tmp_path / "bulk")
    discovery.run_bulk_census()
    assert world.sec.bulk_downloads and not world.sec.bulk_downloads[0].exists()
    assert list((tmp_path / "bulk").iterdir()) == []


def test_run_discovery_dispatches_the_bulk_source() -> None:
    world = _world()
    summary = world.discovery.run_discovery(BULK)
    assert summary.source_kind is DiscoverySourceKind.bulk_submissions_zip
    assert summary.counts["candidates"] == 7


# --- reruns --------------------------------------------------------------------------------------


def test_two_runs_over_the_same_zip_are_idempotent() -> None:
    world = _world()
    first = world.discovery.run_bulk_census()
    before = _state(world)
    second = world.discovery.run_bulk_census()
    assert second.summary.status is RunLifecycleStatus.succeeded
    assert second.candidate_set_sha256 == first.candidate_set_sha256
    assert {c.cik for c in second.candidates} == {c.cik for c in first.candidates}
    assert [c.artifact_id for c in second.candidates] == [c.artifact_id for c in first.candidates]
    assert second.summary.counts["new"] == second.summary.counts["changed"] == 0
    assert second.summary.counts["unchanged"] == 7
    assert _state(world) == before
    manifests = {
        a.artifact_id
        for a in world.artifacts.artifacts.values()
        if a.artifact_type is ArtifactType.candidate_manifest
    }
    assert manifests == {
        first.summary.candidate_manifest_artifact_id,
        second.summary.candidate_manifest_artifact_id,
    }


def _changed_census() -> BulkZipBuilder:
    builder = BulkZipBuilder()
    builder.main(
        scik(1),
        name="Synthetic Resins Holdings Inc",
        sic="2851",
        sic_description="Paints, Varnishes, Lacquers, Enamels & Allied Prods",
        tickers=("SYRH",),
        exchanges=("Nasdaq",),
        former_names=[
            {"name": "Synthetic Resins Inc", "from": "2001-01-01T00:00:00.000Z",
             "to": "2026-11-01T00:00:00.000Z"}
        ],
        filings=periodic_filings(),
    )
    # scik(2) is absent from this census.
    builder.main(scik(3), name="Synthetic Generic Chemicals Co", sic="2834",
                 sic_description="Pharmaceutical Preparations", filings=periodic_filings())
    builder.main(scik(7), name="Synthetic Agrochem NV", sic="2870",
                 sic_description="Agricultural Chemicals", filings=periodic_filings(),
                 state_of_incorporation="P7", business_state="P7", business_foreign=1)
    builder.main(scik(8), name="Synthetic Shell Chemicals Trust", sic="2860",
                 entity_type="other", tickers=(), exchanges=())
    builder.main(scik(9), name="Synthetic Cosmetics Inc", sic="6022",
                 sic_description="State Commercial Banks", filings=periodic_filings())
    builder.main(scik(10), name="Synthetic Gases Co", sic="2810", entity_type="other",
                 tickers=("SYGA",), exchanges=())
    builder.main(scik(11), name="Synthetic Adhesives Inc", sic="2891",
                 sic_description="Adhesives & Sealants", filings=periodic_filings())
    return builder


def test_a_second_run_reports_new_changed_missing_and_transitions() -> None:
    world = _world()
    world.discovery.run_bulk_census()
    world.sec.bulk_zip = _changed_census().build()
    outcome = world.discovery.run_bulk_census()
    counts = outcome.summary.counts
    by_cik = {c.cik: c for c in outcome.candidates}
    assert counts["new"] == 1 and by_cik[scik(11)].outcome == "new"
    assert by_cik[scik(1)].outcome == "changed"
    assert counts["missing"] == counts["missing_newly_marked"] == 1
    missing = world.repo.get_issuer(issuer_id_for(scik(2)))
    assert missing is not None
    assert missing.discovery_presence is DiscoveryPresence.missing_from_latest_run
    assert outcome.known_absent == (scik(2),)
    # Known issuers are re-evaluated even when their SIC left the discovery range (G §4.1).
    assert by_cik[scik(9)].reason == "known_issuer"
    assert by_cik[scik(9)].classification_after is IndustryClassification.review_required
    assert by_cik[scik(3)].classification_after is IndustryClassification.excluded
    assert by_cik[scik(10)].classification_after is IndustryClassification.excluded
    assert counts["became_excluded"] == 2  # scik(3) HR_SIC_PHARMA, scik(10) HR_NON_OPERATING
    assert counts["left_eligible"] == 1  # scik(10) was core
    assert counts["newly_eligible"] == 1  # scik(11)


def test_changed_metadata_closes_and_opens_observation_intervals() -> None:
    world = _world()
    world.discovery.run_bulk_census()
    world.sec.bulk_zip = _changed_census().build()
    world.discovery.run_bulk_census()
    issuer_id = issuer_id_for(scik(1))
    sics = world.repo.list_sic_observations(issuer_id)
    assert [(s.sic, s.is_current) for s in sics] == [("2821", False), ("2851", True)]
    tickers = {(t.ticker, t.is_current) for t in world.repo.list_ticker_observations(issuer_id)}
    assert tickers == {("SYNC", False), ("SYRH", True)}
    aliases = {(a.alias_type, a.name) for a in world.repo.list_aliases(issuer_id)}
    assert ("former_name", "Synthetic Resins Inc") in aliases
    assert ("current_name", "Synthetic Resins Holdings Inc") in aliases
    decisions = world.repo.list_decisions(issuer_id)
    assert [d.classification for d in decisions] == [
        IndustryClassification.core,
        IndustryClassification.adjacent,
    ]
    assert decisions[1].supersedes_decision_id == decisions[0].decision_id


def test_a_missing_issuer_that_reappears_is_present_again() -> None:
    world = _world()
    world.discovery.run_bulk_census()
    world.sec.bulk_zip = _changed_census().build()
    world.discovery.run_bulk_census()
    world.sec.bulk_zip = standard_census().build()
    outcome = world.discovery.run_bulk_census()
    assert outcome.summary.counts["reappeared"] == 1
    back = world.repo.get_issuer(issuer_id_for(scik(2)))
    assert back is not None and back.discovery_presence is DiscoveryPresence.present


def test_a_known_issuer_with_an_unreadable_entry_is_failed_not_missing() -> None:
    world = _world()
    world.discovery.run_bulk_census()
    world.sec.bulk_zip = (
        standard_census().raw(f"CIK{scik(2)}.json", b'{"broken": ').build()
    )
    # scik(2) now has two differing entries: the record is a duplicate conflict.
    outcome = world.discovery.run_bulk_census()
    assert outcome.known_invalid == (scik(2),)
    assert outcome.summary.counts["missing"] == 0
    assert outcome.summary.status is RunLifecycleStatus.partial
    still = world.repo.get_issuer(issuer_id_for(scik(2)))
    assert still is not None and still.discovery_presence is DiscoveryPresence.present


def test_a_manual_decision_stays_until_a_material_change() -> None:
    world = _world()
    world.discovery.run_bulk_census()
    issuer_id = issuer_id_for(scik(9))
    world.eligibility.record_manual_decision(
        ManualDecisionCommand(
            issuer_id=issuer_id,
            classification=IndustryClassification.adjacent,
            business_category=BusinessCategory.specialty_ingredients,
            rationale="Synthetic reviewer rationale: specialty ingredients maker.",
            evidence=[EvidenceRef(kind="reviewer_note", note="synthetic review")],
            reviewer="synthetic-reviewer",
        )
    )
    outcome = world.discovery.run_bulk_census()
    issuer = world.repo.get_issuer(issuer_id)
    assert issuer is not None and issuer.classification is IndustryClassification.adjacent
    decisions = world.repo.list_decisions(issuer_id)
    assert decisions[-1].decision_basis is DecisionBasis.manual
    assert next(c for c in outcome.candidates if c.cik == scik(9)).outcome == "unchanged"


# --- the predicate -------------------------------------------------------------------------------


def test_a_nominated_issuer_outside_the_range_is_a_candidate() -> None:
    world = make_world()
    world.sec.submissions[scik(20)] = submissions_doc(scik(20), sic="3089", name="Synthetic Films")
    world.discovery.nominate(scik(20), "Makes specialty polymer films.", "synthetic-reviewer")
    world.sec.bulk_zip = (
        BulkZipBuilder().main(scik(20), sic="3089", name="Synthetic Films").build()
    )
    outcome = world.discovery.run_bulk_census()
    (candidate,) = outcome.candidates
    assert candidate.reason == "nominated"
    assert outcome.summary.counts["candidate_reasons"] == {"nominated": 1}
    issuer = world.repo.get_issuer(issuer_id_for(scik(20)))
    assert issuer is not None and issuer.discovery_presence is DiscoveryPresence.nominated


def _rules_with_supplemental(sics: list[str]) -> Any:
    raw = yaml.safe_load(DEFAULT_ELIGIBILITY_RULES_PATH.read_text(encoding="utf-8"))
    raw["discovery"]["supplemental_sics"] = sics
    return eligibility_rules_from_mapping(raw)


def test_supplemental_sics_are_candidates_only_when_configured() -> None:
    builder = BulkZipBuilder().main(scik(1), sic="3089", name="Synthetic Plastic Compounds")
    default = _world(builder)
    assert default.discovery.run_bulk_census().candidates == ()
    configured = _world(builder, rules=_rules_with_supplemental(["3089"]))
    (candidate,) = configured.discovery.run_bulk_census().candidates
    assert candidate.reason == "supplemental_sic" and candidate.bucket.value == "supplemental"
    issuer = configured.repo.get_issuer(issuer_id_for(scik(1)))
    assert issuer is not None and issuer.classification is IndustryClassification.review_required


def test_missing_entity_type_blocks_auto_approval_and_non_operating_excludes() -> None:
    builder = (
        BulkZipBuilder()
        .main(scik(1), sic="2821", entity_type=None, filings=periodic_filings())
        .main(scik(2), sic="2821", entity_type="other", filings=periodic_filings())
    )
    world = _world(builder)
    world.discovery.run_bulk_census()
    unknown = world.repo.get_issuer(issuer_id_for(scik(1)))
    excluded = world.repo.get_issuer(issuer_id_for(scik(2)))
    assert unknown is not None and unknown.classification is IndustryClassification.review_required
    assert excluded is not None and excluded.classification is IndustryClassification.excluded
    decision = world.repo.get_decision(unknown.current_decision_id)  # type: ignore[arg-type]
    assert decision is not None and "ENTITY_TYPE_UNKNOWN" in decision.reason_codes


def test_domicile_is_distinguished_for_us_territory_and_foreign_codes() -> None:
    builder = (
        BulkZipBuilder()
        .main(scik(1), sic="2821", state_of_incorporation="DE")
        .main(scik(2), sic="2821", state_of_incorporation="PR", business_state="PR")
        .main(scik(3), sic="2821", state_of_incorporation="P7", business_state="P7",
              business_foreign=1)
        .main(scik(4), sic="2821", state_of_incorporation=None)
    )
    world = _world(builder)
    outcome = world.discovery.run_bulk_census()
    classes = {c.cik: c.facts.domicile_class for c in outcome.candidates}
    assert classes == {
        scik(1): DOMICILE_US_STATE,
        scik(2): DOMICILE_US_TERRITORY,
        scik(3): DOMICILE_CODE_NOT_IN_US_REFERENCE,
        scik(4): "not_reported",
    }
    domiciled = {i.cik: i.us_domiciled for i in world.repo.list_issuers()}
    assert domiciled == {scik(1): True, scik(2): False, scik(3): None, scik(4): None}


def test_multiple_tickers_and_misaligned_exchanges() -> None:
    builder = (
        BulkZipBuilder()
        .main(scik(1), sic="2821", tickers=("AAA", "AAB"), exchanges=("NYSE", "NYSE"))
        .main(scik(2), sic="2821", tickers=("BBB", "BBC"), exchanges=("Nasdaq",))
    )
    world = _world(builder)
    outcome = world.discovery.run_bulk_census()
    facts = {c.cik: c.facts for c in outcome.candidates}
    assert facts[scik(1)].ticker_exchange_aligned is True
    assert facts[scik(2)].ticker_exchange_aligned is False
    assert facts[scik(2)].exchanges == (None, None)
    issuer = world.repo.get_issuer(issuer_id_for(scik(2)))
    assert issuer is not None and issuer.exchange_listing_status is ExchangeListingStatus.listed
    pairs = {(t.ticker, t.exchange) for t in world.repo.list_ticker_observations(issuer.issuer_id)}
    assert pairs == {("BBB", None), ("BBC", None)}


def test_reporting_status_and_latest_periodic_date_come_from_the_entry() -> None:
    world = _world()
    outcome = world.discovery.run_bulk_census()
    facts = {c.cik: c.facts for c in outcome.candidates}
    assert facts[scik(1)].reporting_status is SecReportingStatus.active
    assert facts[scik(1)].last_periodic_filing_date is not None
    assert facts[scik(8)].reporting_status is SecReportingStatus.never_periodic


# --- dry runs and local files ------------------------------------------------------------------


def test_a_dry_run_writes_nothing_and_returns_rule_previews() -> None:
    world = _world()
    outcome = world.discovery.run_bulk_census(dry_run=True)
    assert outcome.persisted is False and outcome.summary.dry_run is True
    assert world.repo.list_issuers() == [] and world.repo._runs == {}
    assert world.artifacts.artifacts == {}
    assert {c.outcome for c in outcome.candidates} == {"preview"}
    resins = next(c for c in outcome.candidates if c.cik == scik(1))
    assert resins.preview is not None
    assert resins.preview.classification is IndustryClassification.core


def test_a_local_snapshot_never_reaches_sec_and_never_persists(tmp_path: Path) -> None:
    world = make_world()
    path = tmp_path / "local.zip"
    path.write_bytes(standard_census().build())
    outcome = world.discovery.census_local_snapshot(path)
    assert world.sec.calls == []
    assert outcome.persisted is False
    assert outcome.source_metadata["acquisition"] == "local_file"
    assert "url" not in outcome.source_metadata and "http_status" not in outcome.source_metadata
    assert outcome.summary.counts["candidates"] == 7
    assert world.repo.list_issuers() == []


def test_hard_excluded_filers_are_listed_with_their_rule_trace_but_never_stored() -> None:
    world = _world()
    outcome = world.discovery.run_bulk_census()
    (pharma,) = outcome.census_only
    assert pharma.cik == scik(4) and pharma.outcome == "census_only"
    assert pharma.classification_after is IndustryClassification.excluded
    assert "HR_SIC_PHARMA" in pharma.preview.reason_codes
    assert world.repo.get_issuer(issuer_id_for(scik(4))) is None


# --- failures ----------------------------------------------------------------------------------


def _service(
    world: World, *, sec: Any = None, staging: Path | None = None
) -> RuleBasedDiscoveryService:
    return RuleBasedDiscoveryService(
        repo=world.repo,
        sec=sec or world.sec,
        filings=world.filings,
        artifacts=world.artifacts,
        eligibility=world.eligibility,
        eligibility_rules=world.eligibility.rules,
        availability_rules=AVAILABILITY_RULES,
        clock=world.clock,
        id_factory=world.ids,
        bulk_staging_dir=staging,
    )


@pytest.mark.parametrize(
    ("responses", "code", "retryable"),
    [
        ((status(403),), ErrorCode.SEC_HTTP_403, False),
        ((status(503),), ErrorCode.SEC_HTTP_5XX, True),
        ((status(404),), ErrorCode.SEC_HTTP_404, False),
        ((ok(b"<html>", content_type="text/html"),), ErrorCode.SEC_BAD_CONTENT_TYPE, False),
    ],
)
def test_sec_refusals_are_recorded_as_failed_runs_and_re_raised(
    tmp_path: Path, responses: tuple[Any, ...], code: ErrorCode, retryable: bool
) -> None:
    server = FakeSecServer().add(BULK_PATH, *responses)
    harness = make_sec_client(tmp_path, server)
    world = make_world()
    discovery = _service(world, sec=harness.client, staging=tmp_path / "bulk")
    with pytest.raises(SecError) as caught:
        discovery.run_bulk_census()
    assert caught.value.code is code and caught.value.retryable is retryable
    (run,) = world.repo._runs.values()
    assert run.status is RunLifecycleStatus.failed
    assert run.error is not None and run.error["code"] == code.value
    assert run.error["retryable"] is retryable
    assert world.repo.list_issuers() == []
    assert list((tmp_path / "bulk").iterdir()) == []


def test_rate_limiting_opens_the_breaker_and_fails_the_run(tmp_path: Path) -> None:
    server = FakeSecServer().add(BULK_PATH, status(429, retry_after="1"))
    harness = make_sec_client(tmp_path, server)
    world = make_world()
    with pytest.raises(SecError) as caught:
        _service(world, sec=harness.client).run_bulk_census()
    assert caught.value.code in (ErrorCode.SEC_HTTP_429, ErrorCode.SEC_CIRCUIT_OPEN)
    assert caught.value.retryable is True
    assert harness.breaker.is_open()
    (run,) = world.repo._runs.values()
    assert run.status is RunLifecycleStatus.failed


def test_the_real_client_streams_the_census_through_the_rate_limiter(tmp_path: Path) -> None:
    body = standard_census().build()
    server = FakeSecServer().add(BULK_PATH, ok(body, content_type="application/zip"))
    harness = make_sec_client(tmp_path, server)
    world = make_world()
    outcome = _service(world, sec=harness.client, staging=tmp_path / "bulk").run_bulk_census()
    assert outcome.summary.status is RunLifecycleStatus.succeeded
    assert server.paths == [BULK_PATH] and harness.limiter.acquired == 1
    assert server.requests[0].headers["user-agent"].startswith("CII Test Suite")
    assert outcome.source_metadata["byte_size"] == len(body)
    assert (entry := harness.log.entries[0]).purpose.value == "bulk_submissions"
    assert entry.bytes == len(body)


def test_egress_refused_by_the_real_client_makes_no_request(tmp_path: Path) -> None:
    server = FakeSecServer()
    harness = make_sec_client(tmp_path, server, egress_authorized=False)
    world = make_world()
    with pytest.raises(SecError) as caught:
        _service(world, sec=harness.client).run_bulk_census()
    assert caught.value.code is ErrorCode.SEC_EGRESS_LOCK_HELD
    assert server.requests == [] and harness.log.entries == []


def test_a_refused_archive_is_a_failed_run_with_its_provenance() -> None:
    world = make_world()
    world.sec.bulk_zip = b"this is not a zip archive"
    with pytest.raises(SecError) as caught:
        world.discovery.run_bulk_census()
    assert caught.value.details["failure"] == "bulk_zip_not_a_zip"
    (run,) = world.repo._runs.values()
    assert run.status is RunLifecycleStatus.failed
    assert run.source_metadata["sha256"]
    assert run.error is not None and run.error["failure"] == "bulk_zip_not_a_zip"
    assert not world.sec.bulk_downloads[0].exists()


def test_candidates_that_cannot_be_stored_make_the_run_failed() -> None:
    world = _world()
    world.artifacts.fail = True
    outcome = world.discovery.run_bulk_census()
    assert outcome.summary.status is RunLifecycleStatus.failed
    assert outcome.summary.counts["failed"] == 7
    assert {c.failure for c in outcome.candidates} == {"STORE_WRITE_FAILED"}


def test_an_invalid_or_unexpected_entry_makes_the_run_partial() -> None:
    invalid = _world(standard_census().raw(f"CIK{scik(30)}.json", b"{not json"))
    outcome = invalid.discovery.run_bulk_census()
    assert outcome.summary.status is RunLifecycleStatus.partial
    assert outcome.summary.counts["invalid"] == 1
    assert outcome.summary.counts["invalid_reasons"] == {"json_invalid": 1}
    unexpected = _world(standard_census().raw("README.txt", b"hello"))
    outcome = unexpected.discovery.run_bulk_census()
    assert outcome.summary.status is RunLifecycleStatus.partial
    assert outcome.source_metadata["entry_naming_a24"] == "exceptions_found"


def test_an_interrupted_run_is_recorded_as_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    world = _world()
    original: Callable[..., None] = world.repo.save_aliases
    calls = {"n": 0}

    def flaky(aliases: Any) -> None:
        calls["n"] += 1
        if calls["n"] == 3:
            raise RuntimeError("synthetic crash")
        original(aliases)

    monkeypatch.setattr(world.repo, "save_aliases", flaky)
    with pytest.raises(RuntimeError):
        world.discovery.run_bulk_census()
    (run,) = world.repo._runs.values()
    assert run.status is RunLifecycleStatus.failed
    assert run.error == {"code": "TOOL_FAILED", "failure": "bulk_run_interrupted"}


def test_every_record_is_accounted_for_in_the_counts() -> None:
    builder = (
        standard_census()
        .raw(f"CIK{scik(30)}.json", b"{bad")
        .raw("CIK0000000000.json", b"{}")
        .main(scik(1), sic="2821", filings=periodic_filings())  # conflicting duplicate
        .raw("notes.txt", b"x")
        .page(scik(2), 1)
    )
    world = _world(builder)
    counts = world.discovery.run_bulk_census().summary.counts
    entries = counts["archive_entries_total"]
    assert entries == (
        counts["archive_main_entries"]
        + counts["archive_page_entries"]
        + counts["archive_unexpected_entries"]
        + counts["archive_unsafe_name_entries"]
    )
    assert counts["archive_main_entries"] == (
        counts["archive_duplicate_extra_entries"]
        + counts["archive_invalid_cik_entries"]
        + counts["records_examined"]
    )
    assert counts["records_examined"] == counts["records_valid"] + counts["records_invalid"]
    assert counts["unique_valid_ciks"] == counts["records_valid"]
    assert counts["reconciliation_failures"] == 0


def test_a_cii_error_from_the_store_never_escapes_a_single_candidate() -> None:
    world = _world()

    def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise CIIError(ErrorCode.STORE_WRITE_FAILED, retryable=True, user_message="store down")

    world.artifacts.register_original_bytes = refuse  # type: ignore[method-assign]
    outcome = world.discovery.run_bulk_census()
    assert outcome.summary.counts["failed"] == 7
    assert outcome.summary.status is RunLifecycleStatus.failed
