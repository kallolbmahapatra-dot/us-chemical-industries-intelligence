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
    assert issuer.us_domiciled is True and issuer.domicile_rule_version == "domicile.v1"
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


def test_bulk_zip_discovery_downloads_through_the_sec_client_and_records_a_refusal() -> None:
    # D-7 is implemented (ADR-0006): the bulk source no longer raises NotImplementedInPhaseError.
    # Its full behaviour is covered by test_bulk_discovery.py; here the dispatch and the refusal.
    world = make_world()
    world.sec.bulk_zip = SecError(
        ErrorCode.SEC_EGRESS_LOCK_HELD, retryable=False, user_message="not authorized"
    )
    with pytest.raises(SecError) as caught:
        world.discovery.run_discovery(
            DiscoverySource(kind=DiscoverySourceKind.bulk_submissions_zip)
        )
    assert caught.value.code is ErrorCode.SEC_EGRESS_LOCK_HELD
    assert world.sec.calls == [("bulk_submissions", "")]
    runs = list(world.repo._runs.values())
    assert len(runs) == 1 and runs[0].status is RunLifecycleStatus.failed
    assert runs[0].error is not None and runs[0].error["code"] == "SEC_EGRESS_LOCK_HELD"
    assert world.repo.list_issuers() == []
