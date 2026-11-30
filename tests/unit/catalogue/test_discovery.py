"""Discovery and refresh (G §4.1-§4.6, §4.11) with a fake SEC client and fake registries."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from cii.catalogue.discovery import (
    FilingFact,
    listing_status,
    plan_sic_update,
    plan_ticker_update,
    reporting_status,
    resolve_domicile,
    ticker_pairs,
)
from cii.contracts.enums import (
    ArtifactType,
    DiscoveryPresence,
    DiscoverySourceKind,
    ErrorCode,
    ExchangeListingStatus,
    IndustryClassification,
    RunLifecycleStatus,
    SecReportingStatus,
)
from cii.contracts.errors import SecError, ToolInputError
from cii.contracts.ids import issuer_id_for
from cii.contracts.issuer import DiscoverySource
from cii.contracts.sec_payloads import SubmissionsPage
from tests.fakes.catalogue import FilingSpec, sec_unavailable, submissions_doc, submissions_payload
from tests.unit.catalogue.support import NOW, TODAY_ET, US_CODES, SequentialIds, cik, make_world

CODES = {c.code: c for c in US_CODES}
SUBMISSIONS = DiscoverySource(kind=DiscoverySourceKind.submissions_api)


def periodic_history() -> list[FilingSpec]:
    return [
        FilingSpec("10-K", date(2026, 2, 20), date(2025, 12, 31)),
        FilingSpec("10-Q", date(2026, 5, 1), date(2026, 3, 31)),
        FilingSpec("10-Q", date(2026, 8, 1), date(2026, 6, 30)),
        FilingSpec("10-Q", date(2026, 11, 1), date(2026, 9, 30)),
        FilingSpec("8-K", date(2026, 3, 3), None, ("2.02", "9.01")),
        FilingSpec("4", date(2026, 3, 4), None),
    ]


# --- pure helpers -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("days_ago", "expected"),
    [
        (0, SecReportingStatus.active),
        (547, SecReportingStatus.active),
        (548, SecReportingStatus.inactive),
    ],
)
def test_reporting_status_uses_548_trailing_dates(
    days_ago: int, expected: SecReportingStatus
) -> None:
    filed = TODAY_ET - timedelta(days=days_ago)
    status, last = reporting_status(
        [FilingFact("10-K", filed)], TODAY_ET, active_within_dates=548, history_complete=True
    )
    assert status is expected and last == filed


def test_reporting_status_deregistered_never_periodic_and_unknown() -> None:
    history = [FilingFact("10-K", date(2026, 1, 5)), FilingFact("15-12G", date(2026, 3, 1))]
    assert reporting_status(history, TODAY_ET, active_within_dates=548, history_complete=True)[
        0
    ] is (SecReportingStatus.deregistered)
    old_dereg = [FilingFact("15-12G", date(2025, 3, 1)), FilingFact("10-Q", date(2026, 3, 1))]
    assert reporting_status(old_dereg, TODAY_ET, active_within_dates=548, history_complete=True)[
        0
    ] is (SecReportingStatus.active)
    only_8k = [FilingFact("8-K", date(2026, 3, 1)), FilingFact("10-K/A", date(2026, 3, 2))]
    assert reporting_status(only_8k, TODAY_ET, active_within_dates=548, history_complete=True)[
        0
    ] is (SecReportingStatus.never_periodic)
    assert reporting_status(only_8k, TODAY_ET, active_within_dates=548, history_complete=False)[
        0
    ] is (SecReportingStatus.unknown)
    foreign = [FilingFact("20-F", date(2026, 4, 1))]
    assert reporting_status(foreign, TODAY_ET, active_within_dates=548, history_complete=True)[
        0
    ] is (SecReportingStatus.active)


def test_listing_status() -> None:
    assert listing_status(["ABC"], ["NYSE"]) is ExchangeListingStatus.listed
    assert listing_status([], []) is ExchangeListingStatus.not_listed
    assert listing_status(["ABC"], [None]) is ExchangeListingStatus.unknown
    assert listing_status([], ["NYSE"]) is ExchangeListingStatus.unknown


def test_domicile_from_the_reference_table() -> None:
    us = resolve_domicile(submissions_doc(cik(1), state_of_incorporation="DE"), CODES.get)
    assert (us.incorporation_code, us.incorporation_jurisdiction, us.incorporation_country) == (
        "DE",
        "Delaware",
        "US",
    )
    assert us.us_domiciled is True and us.business_address_country == "US"
    territory = resolve_domicile(submissions_doc(cik(1), state_of_incorporation="PR"), CODES.get)
    assert territory.us_domiciled is False and territory.incorporation_country == "PR"


def test_an_empty_submissions_code_falls_back_to_the_filing_header_state() -> None:
    # SEC leaves stateOfIncorporation empty for some domestic filers (e.g. Mosaic, Avient); their
    # SGML filing headers still state the incorporation (domicile.v1+header_fallback).
    doc = submissions_doc(cik(1), state_of_incorporation="")
    resolved = resolve_domicile(doc, CODES.get, header_state="de")
    assert resolved.us_domiciled is True and resolved.incorporation_code == "DE"
    # the submissions value always wins when present
    explicit = submissions_doc(cik(1), state_of_incorporation="PR")
    assert resolve_domicile(explicit, CODES.get, header_state="DE").incorporation_code == "PR"
    # no header either: unknown, never False
    assert resolve_domicile(doc, CODES.get, header_state=None).us_domiciled is None


@pytest.mark.parametrize("code", [None, "", "L2", "X9"])
def test_unknown_or_empty_incorporation_code_is_none_never_false(code: str | None) -> None:
    doc = submissions_doc(
        cik(1), state_of_incorporation=code, business_state="L2", business_foreign=1
    )
    result = resolve_domicile(doc, CODES.get)
    assert result.us_domiciled is None
    assert result.incorporation_code is None and result.incorporation_jurisdiction is None
    assert result.business_address_country is None


def test_ticker_pairs_and_mismatched_arrays() -> None:
    doc = submissions_doc(
        cik(1), tickers=["abc", "ABC-P", "bad ticker!"], exchanges=["NYSE", None, "X"]
    )
    assert ticker_pairs(doc) == [("ABC", "NYSE"), ("ABC-P", None)]
    mismatched = submissions_doc(cik(1), tickers=["ABC", "XYZ"], exchanges=["NYSE"])
    assert ticker_pairs(mismatched) == [("ABC", None), ("XYZ", None)]


def test_ticker_intervals_open_touch_and_close() -> None:
    ids = SequentialIds(100)
    issuer = issuer_id_for(cik(1))
    first = plan_ticker_update(
        [],
        [("ABC", "NYSE"), ("ABC", "NYSE")],
        issuer_id=issuer,
        source="submissions_api",
        now_at=NOW,
        new_id=ids,
    )
    assert len(first.insert) == 1 and not first.touch and not first.close
    later = NOW + timedelta(days=1)
    second = plan_ticker_update(
        list(first.insert),
        [("ABC", "NASDAQ"), ("XYZ", None)],
        issuer_id=issuer,
        source="submissions_api",
        now_at=later,
        new_id=ids,
    )
    assert second.close == (first.insert[0].observation_id,)
    assert [(o.ticker, o.exchange) for o in second.insert] == [("ABC", "NASDAQ"), ("XYZ", None)]
    other_source = plan_ticker_update(
        list(first.insert), [], issuer_id=issuer, source="cover_page_xbrl", now_at=later, new_id=ids
    )
    assert other_source.close == ()  # intervals are per source


def test_sic_intervals() -> None:
    ids = SequentialIds(200)
    issuer = issuer_id_for(cik(1))
    opened = plan_sic_update(
        [],
        "2821",
        "Plastics",
        issuer_id=issuer,
        source="submissions_api",
        now_at=NOW,
        run_id=None,
        new_id=ids,
    )
    same = plan_sic_update(
        list(opened.insert),
        "2821",
        "Plastics",
        issuer_id=issuer,
        source="submissions_api",
        now_at=NOW,
        run_id=None,
        new_id=ids,
    )
    assert same.touch == (opened.insert[0].observation_id,) and not same.insert
    changed = plan_sic_update(
        list(opened.insert),
        "2860",
        "Organic",
        issuer_id=issuer,
        source="submissions_api",
        now_at=NOW,
        run_id=None,
        new_id=ids,
    )
    assert changed.close == (opened.insert[0].observation_id,) and changed.insert[0].sic == "2860"
    missing = plan_sic_update(
        list(opened.insert),
        None,
        None,
        issuer_id=issuer,
        source="submissions_api",
        now_at=NOW,
        run_id=None,
        new_id=ids,
    )
    assert (missing.touch, missing.close, missing.insert) == ((), (), ())


# --- refresh_issuer -----------------------------------------------------------------------------


def test_refresh_issuer_builds_the_issuer_from_submissions() -> None:
    world = make_world()
    c = cik(1001)
    world.sec.submissions[c] = submissions_doc(
        c,
        name="Alpha Polymers Inc /DE/",
        former_names=[
            {
                "name": "Alpha Plastics Corp",
                "from": "2001-01-01T00:00:00.000Z",
                "to": "2010-05-01T00:00:00.000Z",
            }
        ],
        filings=periodic_history(),
    )
    snapshot = world.discovery.refresh_issuer("1001")
    issuer = snapshot.issuer
    assert issuer.issuer_id == issuer_id_for(c) and issuer.cik == c
    assert issuer.current_sic == "2821" and issuer.entity_type == "operating"
    assert issuer.sec_reporting_status is SecReportingStatus.active
    assert issuer.last_periodic_filing_date == date(2026, 11, 1)
    assert issuer.exchange_listing_status is ExchangeListingStatus.listed
    assert issuer.us_domiciled is True and issuer.domicile_rule_version == "domicile.v1+header_fallback"
    assert issuer.fiscal_year_end_mmdd == "1231"
    assert issuer.classification is IndustryClassification.core
    assert issuer.current_decision is not None
    assert snapshot.latest_submissions_artifact_id in world.artifacts.artifacts
    former = [a for a in issuer.aliases if a.alias_type == "former_name"]
    assert former[0].sec_valid_from == date(2001, 1, 1) and former[0].sec_valid_to == date(
        2010, 5, 1
    )
    normalized = {a.normalized_name for a in world.repo.list_aliases(issuer.issuer_id)}
    assert normalized == {"ALPHA POLYMERS INC", "ALPHA PLASTICS CORP"}
    assert [(t.ticker, t.exchange, t.is_current) for t in issuer.tickers] == [
        ("SYNC", "NYSE", True)
    ]
    assert [(s.sic, s.is_current) for s in issuer.sic_history] == [("2821", True)]
    # the filing registry received the tracked forms only (Form 4 is not tracked)
    assert {f.form for f in world.filings.filings.values()} == {"10-K", "10-Q", "8-K"}


def test_a_second_refresh_closes_changed_observations() -> None:
    world = make_world()
    c = cik(1002)
    world.sec.submissions[c] = submissions_doc(c, filings=periodic_history())
    world.discovery.refresh_issuer(c)
    world.clock.advance(timedelta(days=3))
    world.sec.submissions[c] = submissions_doc(
        c,
        sic="2860",
        sic_description="Industrial Organic",
        tickers=["SYNX"],
        exchanges=["NASDAQ"],
        filings=periodic_history(),
    )
    issuer = world.discovery.refresh_issuer(c).issuer
    tickers = {(t.ticker, t.is_current) for t in issuer.tickers}
    assert tickers == {("SYNC", False), ("SYNX", True)}
    sics = {(s.sic, s.is_current) for s in issuer.sic_history}
    assert sics == {("2821", False), ("2860", True)}
    assert issuer.first_seen_at == NOW and issuer.last_seen_at == NOW + timedelta(days=3)


def test_unknown_incorporation_code_stores_null_domicile() -> None:
    world = make_world()
    c = cik(1003)
    world.sec.submissions[c] = submissions_doc(
        c, state_of_incorporation="L2", filings=periodic_history()
    )
    issuer = world.discovery.refresh_issuer(c).issuer
    assert issuer.us_domiciled is None and issuer.incorporation_code is None


def test_history_since_fetches_the_older_pages() -> None:
    world = make_world()
    c = cik(1004)
    page_name = f"CIK{c}-submissions-001.json"
    files = [
        {"name": page_name, "filingCount": 1, "filingFrom": "2015-01-01", "filingTo": "2019-12-31"},
        {
            "name": f"CIK{c}-submissions-000.json",
            "filingCount": 1,
            "filingFrom": "2005-01-01",
            "filingTo": "2009-12-31",
        },
    ]
    world.sec.submissions[c] = submissions_doc(c, filings=periodic_history(), files=files)
    old = submissions_payload(
        c,
        filings=[
            FilingSpec("10-K", date(2019, 3, 1), date(2018, 12, 31), accession=f"{c}-19-000001")
        ],
    )
    world.sec.pages[page_name] = SubmissionsPage.model_validate(old["filings"]["recent"])
    world.discovery.refresh_issuer(c, history_since=date(2018, 1, 1))
    assert ("page", page_name) in world.sec.calls
    assert ("page", f"CIK{c}-submissions-000.json") not in world.sec.calls
    assert any(f.accession_number == f"{c}-19-000001" for f in world.filings.filings.values())
    page_snapshots = [
        a
        for a in world.artifacts.artifacts.values()
        if a.artifact_type.value == "submissions_page_json"
    ]
    assert len(page_snapshots) == 1


def test_refresh_rejects_an_invalid_cik_and_propagates_sec_errors() -> None:
    world = make_world()
    with pytest.raises(ToolInputError):
        world.discovery.refresh_issuer("not-a-cik")
    world.sec.submissions[cik(5)] = sec_unavailable()
    with pytest.raises(SecError) as caught:
        world.discovery.refresh_issuer(cik(5))
    assert caught.value.code is ErrorCode.SEC_HTTP_5XX


def test_nominate_marks_the_issuer_nominated() -> None:
    world = make_world()
    c = cik(1005)
    world.sec.submissions[c] = submissions_doc(
        c, sic="3089", sic_description="Plastics Products", filings=periodic_history()
    )
    snapshot = world.discovery.nominate(c, "Large resin converter worth reviewing.", "alice")
    issuer = snapshot.issuer
    assert issuer.discovery_presence is DiscoveryPresence.nominated
    assert issuer.classification is IndustryClassification.review_required
    decision = issuer.current_decision
    assert decision is not None and "NOMINATED" in decision.reason_codes
    assert any(e.kind == "reviewer_note" and "alice" in e.note for e in decision.evidence)
    with pytest.raises(ToolInputError):
        world.discovery.nominate(c, " ", "alice")


# --- run_discovery ------------------------------------------------------------------------------


def discovery_world():  # type: ignore[no-untyped-def]
    in_range, pharma, software, known_out, flaky, gone = (cik(n) for n in (11, 12, 13, 14, 15, 16))
    world = make_world(candidates=[in_range, pharma, software, flaky, "bad!", in_range])
    world.sec.submissions[known_out] = submissions_doc(
        known_out, sic="2821", filings=periodic_history()
    )
    world.discovery.refresh_issuer(known_out)  # a known issuer whose SIC later leaves the range
    world.sec.submissions[gone] = submissions_doc(gone, sic="2821", filings=periodic_history())
    world.discovery.refresh_issuer(gone)
    world.sec.submissions[known_out] = submissions_doc(
        known_out, sic="5160", filings=periodic_history()
    )
    del world.sec.submissions[gone]  # 404 from now on
    world.sec.submissions[in_range] = submissions_doc(
        in_range, sic="2860", filings=periodic_history()
    )
    world.sec.submissions[pharma] = submissions_doc(pharma, sic="2834", filings=periodic_history())
    world.sec.submissions[software] = submissions_doc(
        software, sic="7372", filings=periodic_history()
    )
    world.sec.submissions[flaky] = sec_unavailable()
    return world, (in_range, pharma, software, known_out, flaky, gone)


def test_run_discovery_applies_the_predicate_and_records_the_run() -> None:
    world, (in_range, pharma, software, known_out, _flaky, gone) = discovery_world()
    summary = world.discovery.run_discovery(SUBMISSIONS)
    assert summary.status is RunLifecycleStatus.partial  # one transient failure
    counts = summary.counts
    assert counts["scanned"] == 6 and counts["candidates"] == 2
    assert counts["new"] == 1 and counts["missing"] == 1 and counts["failed"] == 1
    assert counts["invalid"] == 1
    assert counts["excluded_by_sic"] == {"2834": 1, "7372": 1}
    assert counts["by_sic"] == {"2860": 1, "5160": 1}
    assert world.repo.find_issuer_by_cik(in_range) is not None
    assert world.repo.find_issuer_by_cik(pharma) is None  # excluded, not stored
    assert world.repo.find_issuer_by_cik(software) is None
    known = world.repo.find_issuer_by_cik(known_out)
    assert known is not None and known.current_sic == "5160"
    assert known.classification is IndustryClassification.review_required  # never dropped
    missing = world.repo.find_issuer_by_cik(gone)
    assert (
        missing is not None
        and missing.discovery_presence is DiscoveryPresence.missing_from_latest_run
    )
    run = world.repo.get_discovery_run(summary.run_id)
    assert (
        run is not None and run.status is RunLifecycleStatus.partial and run.finished_at is not None
    )
    assert summary.candidate_manifest_artifact_id in world.artifacts.artifacts
    new = world.repo.find_issuer_by_cik(in_range)
    assert new is not None and new.first_discovery_run_id == summary.run_id
    assert new.last_seen_run_id == summary.run_id


def test_dry_run_writes_nothing() -> None:
    world, (in_range, *_rest) = discovery_world()
    issuers_before = len(world.repo.list_issuers())
    summary = world.discovery.run_discovery(SUBMISSIONS, dry_run=True)
    assert summary.dry_run and summary.counts["new"] == 1
    assert world.repo.get_discovery_run(summary.run_id) is None
    assert world.repo.find_issuer_by_cik(in_range) is None
    assert len(world.repo.list_issuers()) == issuers_before
    assert summary.candidate_manifest_artifact_id is None


def test_a_run_where_everything_fails_is_failed() -> None:
    world = make_world(candidates=[cik(21)])
    world.sec.submissions[cik(21)] = sec_unavailable()
    assert world.discovery.run_discovery(SUBMISSIONS).status is RunLifecycleStatus.failed


def _entry(cik_value: str, **kwargs: object) -> bytes:
    import json

    return json.dumps(submissions_payload(cik_value, **kwargs)).encode("utf-8")  # type: ignore[arg-type]


BULK = DiscoverySource(kind=DiscoverySourceKind.bulk_submissions_zip)


def test_the_bulk_census_discovers_every_in_range_filer_from_one_download() -> None:
    world = make_world()
    in_range, pharma, outside, no_sic_key = cik(31), cik(32), cik(33), cik(34)
    history = [FilingSpec("10-K", date(2026, 2, 20), date(2025, 12, 31))]
    no_sic = submissions_payload(no_sic_key, sic="2821", filings=history)
    no_sic.pop("sic")  # no "sic" key: the byte scan cannot decide, so the entry is parsed
    no_sic.pop("sicDescription", None)
    import json

    world.sec.bulk_entries = {
        f"CIK{in_range}.json": _entry(in_range, sic="2810", filings=history),
        f"CIK{pharma}.json": _entry(pharma, sic="2834", filings=history),
        f"CIK{outside}.json": _entry(outside, sic="3711", filings=history),
        f"CIK{no_sic_key}.json": json.dumps(no_sic).encode("utf-8"),
        f"CIK{in_range}-submissions-001.json": b"{}",  # an older-filings page: not a main entry
        "README.txt": b"not an entry",
    }
    summary = world.discovery.run_discovery(BULK)
    assert summary.source_kind is DiscoverySourceKind.bulk_submissions_zip
    assert summary.status is RunLifecycleStatus.succeeded
    assert summary.counts["scanned"] == 4
    assert summary.counts["candidates"] == 1 and summary.counts["new"] == 1
    assert summary.counts["excluded_by_sic"] == {"2834": 1, "3711": 1, "none": 1}
    assert world.sec.calls == [("bulk", "submissions.zip")]  # one SEC request for the census
    issuer = world.repo.find_issuer_by_cik(in_range)
    assert issuer is not None and issuer.current_sic == "2810"
    assert world.repo.find_issuer_by_cik(pharma) is None
    assert world.repo.find_issuer_by_cik(outside) is None
    snapshot = world.artifacts.artifacts[issuer.latest_submissions_artifact_id]
    assert snapshot.artifact_type is ArtifactType.bulk_candidate_extract
    run = world.repo.get_discovery_run(summary.run_id)
    assert run is not None and run.source_metadata["source"] == "bulk_submissions_zip"
    assert run.source_metadata["byte_size"] > 0


def test_the_census_finds_supplemental_sic_filers_and_refreshes_nominated_issuers() -> None:
    """D-06: supplemental SICs are candidates sent to review; any other SIC needs a nomination."""
    world = make_world()
    plastics, distributor, lubricants, retailer, nominated = (cik(n) for n in (71, 72, 73, 74, 75))
    history = [FilingSpec("10-K", date(2026, 2, 20), date(2025, 12, 31))]
    world.sec.submissions[nominated] = submissions_doc(nominated, sic="5200", filings=periodic_history())
    world.discovery.nominate(nominated, "Its annual report describes a paint manufacturer.", "cii-operator")
    world.sec.bulk_entries = {
        f"CIK{plastics}.json": _entry(plastics, sic="3089", filings=history),
        f"CIK{distributor}.json": _entry(distributor, sic="5160", filings=history),
        f"CIK{lubricants}.json": _entry(lubricants, sic="2990", filings=history),
        f"CIK{retailer}.json": _entry(retailer, sic="5200", filings=history),  # same SIC, not nominated
        f"CIK{nominated}.json": _entry(nominated, sic="5200", filings=history),
    }
    summary = world.discovery.run_discovery(BULK)
    assert summary.status is RunLifecycleStatus.succeeded
    assert summary.counts["candidates"] == 4 and summary.counts["new"] == 3
    assert summary.counts["by_sic"] == {"2990": 1, "3089": 1, "5160": 1, "5200": 1}
    assert summary.counts["excluded_by_sic"] == {"5200": 1}
    assert world.repo.find_issuer_by_cik(retailer) is None  # an unrelated SIC is never stored
    for found in (plastics, distributor, lubricants):
        issuer = world.repo.find_issuer_by_cik(found)
        assert issuer is not None and issuer.classification is IndustryClassification.review_required
        decision = world.repo.get_decision(issuer.current_decision_id)  # type: ignore[arg-type]
        assert decision is not None and "SUPPLEMENTAL_SIC" in decision.reason_codes
    kept = world.repo.find_issuer_by_cik(nominated)
    assert kept is not None and kept.discovery_presence is DiscoveryPresence.nominated
    assert kept.classification is IndustryClassification.review_required  # a candidate, not approved
    run = world.repo.get_discovery_run(summary.run_id)
    assert run is not None
    assert run.discovery_config["supplemental_sics"] == ["2990", "3080", "3081", "3086", "3089", "5160"]


def test_the_census_reevaluates_known_issuers_and_marks_absent_ones_missing() -> None:
    world = make_world(candidates=[cik(41), cik(42)])
    history = [FilingSpec("10-K", date(2026, 2, 20), date(2025, 12, 31))]
    world.sec.submissions[cik(41)] = submissions_doc(cik(41), filings=history)
    world.sec.submissions[cik(42)] = submissions_doc(cik(42), filings=history)
    world.discovery.run_discovery(SUBMISSIONS)
    # cik 41 moved out of the SIC range; cik 42 is absent from today's ZIP
    world.sec.bulk_entries = {f"CIK{cik(41)}.json": _entry(cik(41), sic="5160", filings=history)}
    summary = world.discovery.run_discovery(BULK)
    assert summary.counts["candidates"] == 1  # a known CIK is always applied
    moved = world.repo.find_issuer_by_cik(cik(41))
    assert moved is not None and moved.current_sic == "5160"
    absent = world.repo.find_issuer_by_cik(cik(42))
    assert absent is not None
    assert absent.discovery_presence is DiscoveryPresence.missing_from_latest_run
    assert summary.counts["missing"] == 1


def test_the_census_refuses_oversized_entries_and_reports_a_failed_download() -> None:
    from cii.catalogue import discovery as module

    world = make_world()
    world.sec.bulk_entries = {f"CIK{cik(51)}.json": b"{" + b" " * 4096 + b"}"}
    original = module.MAX_BULK_ENTRY_BYTES
    module.MAX_BULK_ENTRY_BYTES = 1024
    try:
        summary = world.discovery.run_discovery(BULK)
    finally:
        module.MAX_BULK_ENTRY_BYTES = original
    assert summary.counts["failed"] == 1 and summary.counts["candidates"] == 0
    assert summary.status is RunLifecycleStatus.failed
    world.sec.bulk_error = sec_unavailable()
    failed = world.discovery.run_discovery(BULK)
    assert failed.status is RunLifecycleStatus.failed
    run = world.repo.get_discovery_run(failed.run_id)
    assert run is not None and run.source_metadata.get("error")


def test_a_dry_run_census_stores_nothing() -> None:
    world = make_world()
    history = [FilingSpec("10-K", date(2026, 2, 20), date(2025, 12, 31))]
    world.sec.bulk_entries = {f"CIK{cik(61)}.json": _entry(cik(61), filings=history)}
    summary = world.discovery.run_discovery(BULK, dry_run=True)
    assert summary.counts["candidates"] == 1 and summary.counts["new"] == 1
    assert world.repo.find_issuer_by_cik(cik(61)) is None
    assert world.repo.get_discovery_run(summary.run_id) is None


@pytest.mark.parametrize("track", [True, False])
def test_filing_rows_of_an_issuer_that_is_not_sec_active_are_optional(track: bool) -> None:
    """Free-tier capacity gate (2026-11-30): with CII_DISCOVERY_TRACK_INACTIVE_FILINGS=false the
    issuer, its status and its submissions snapshot are recorded, its filing-row history is not.
    An active issuer's filings are always tracked."""
    world = make_world(track_inactive_filings=track)
    old, live = cik(2001), cik(2002)
    stale = [FilingSpec("10-K", date(2018, 2, 20), date(2017, 12, 31))]  # last periodic filing 2018
    world.sec.submissions[old] = submissions_doc(old, name="Old Chem Corp", filings=stale)
    world.sec.submissions[live] = submissions_doc(live, name="Live Chem Corp", filings=periodic_history())
    inactive = world.discovery.refresh_issuer(old)
    active = world.discovery.refresh_issuer(live)
    assert inactive.issuer.sec_reporting_status is not SecReportingStatus.active
    assert inactive.latest_submissions_artifact_id in world.artifacts.artifacts
    old_filings = [f for f in world.filings.filings.values() if any(link.cik == old for link in f.linked_issuers)]
    live_filings = [f for f in world.filings.filings.values() if any(link.cik == live for link in f.linked_issuers)]
    assert active.issuer.sec_reporting_status is SecReportingStatus.active and live_filings
    assert bool(old_filings) is track

