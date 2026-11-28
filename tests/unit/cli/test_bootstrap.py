"""The operator bootstrap runs the whole pipeline over the offline synthetic world.

Discovery from the seed universe, availability (Company Facts -> facts), ingestion of the latest
10-K, and a serving index created, built, verified and activated -- the same sequence as the
full-application test, through ``cii.cli.bootstrap.run_bootstrap``. Nothing leaves the process:
SEC is a MockTransport, Qdrant and the embedding model are fakes.
"""

from __future__ import annotations

import csv
import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

from cii.app_services.composition import build_application
from cii.catalogue.eligibility import REVIEW_COLUMNS
from cii.catalogue.rules import Nomination
from cii.cli import bootstrap
from cii.config import ConfigurationError
from cii.contracts.enums import (
    BusinessCategory,
    DiscoveryPresence,
    FormFamily,
    IndexStatus,
    IndustryClassification,
    StageStatus,
)
from cii.deploy.bootstrap_role import BootstrapState, route
from tests.e2e_offline import scenario
from tests.integration_app import second_issuer


def test_seed_file_lists_ten_digit_ciks_without_duplicates() -> None:
    seeds = bootstrap.load_seed_ciks()
    assert len(seeds) >= 10
    assert len(set(seeds)) == len(seeds)
    assert all(len(cik) == 10 and cik.isdigit() for cik in seeds)


def test_canary_hash_ignores_float_noise_below_the_rounding() -> None:
    base = [0.123456, -0.5, 0.25]
    assert bootstrap.canary_hash(base) == bootstrap.canary_hash([0.1234561, -0.5000001, 0.25])
    assert bootstrap.canary_hash(base) != bootstrap.canary_hash([0.1236, -0.5, 0.25])


def test_plan_arguments_are_validated() -> None:
    args = bootstrap._parser().parse_args(["--forms", "10-K,10-Q", "--per-form", "2"])
    plan = bootstrap.plan_from_args(args)
    assert plan.forms == (FormFamily.form_10k, FormFamily.form_10q)
    assert plan.per_form == 2
    with pytest.raises(ConfigurationError):
        bootstrap.plan_from_args(bootstrap._parser().parse_args(["--forms", "8-K"]))
    with pytest.raises(ConfigurationError):
        bootstrap.plan_from_args(bootstrap._parser().parse_args(["--per-form", "0"]))


def test_the_bootstrap_takes_a_fresh_deployment_to_a_serving_index(tmp_path: Path) -> None:
    providers = scenario.providers(tmp_path, candidate_ciks=())  # the seed comes from settings
    settings = scenario.settings(
        tmp_path / "work", extra={"CII_DISCOVERY_SEED_CIKS": scenario.CIK}
    )
    app = build_application(settings, overrides=providers.overrides(None))
    events: list[dict[str, Any]] = []
    try:
        report = bootstrap.run_bootstrap(
            app,
            bootstrap.BootstrapPlan(index_id=scenario.INDEX_ID),
            seed_ciks=settings.discovery_seed_ciks,
            progress=events.append,
        )
        assert report.errors == []
        assert (report.discovered, report.publishable, report.filings_ingested) == (1, 1, 1)
        assert report.index_status == IndexStatus.ready.value
        serving = app.index_service.serving_index()  # type: ignore[union-attr]
        assert serving.index_id == scenario.INDEX_ID and serving.is_serving_active
        tenk = app.filings.get_filing(scenario.TENK)
        assert tenk.stage_status.index is StageStatus.succeeded
        names = [event["event"] for event in events]
        assert names[0] == "discovery_started" and names[-1] == "bootstrap_finished"
        assert "index_activated" in names

        # A rerun is idempotent: nothing new to ingest, the index already serves.
        again = bootstrap.run_bootstrap(
            app,
            bootstrap.BootstrapPlan(index_id=scenario.INDEX_ID),
            seed_ciks=settings.discovery_seed_ciks,
            progress=lambda _event: None,
        )
        assert again.errors == []
        assert again.index_status == IndexStatus.ready.value
    finally:
        app.close()


def test_the_committed_nominations_are_what_the_entry_points_apply() -> None:
    nominations = bootstrap.load_bootstrap_nominations()
    assert len(nominations) >= 10
    assert all(len(n.cik) == 10 and n.cik.isdigit() for n in nominations)
    assert len({n.cik for n in nominations}) == len(nominations)


def test_a_nominated_issuer_is_a_candidate_that_only_a_review_can_make_eligible(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An issuer SEC lists outside every discovery SIC: nominated, evaluated, decided by review."""
    outside = second_issuer.submissions2()
    outside["sic"], outside["sicDescription"] = "5200", "Retail-Building Materials, Hardware, Garden Supply"
    monkeypatch.setattr(second_issuer, "submissions2", lambda: outside)
    providers = scenario.providers(tmp_path, candidate_ciks=())
    second_issuer.add_second_issuer(providers.sec)
    settings = scenario.settings(tmp_path / "work", extra={"CII_DISCOVERY_SEED_CIKS": scenario.CIK})
    app = build_application(settings, overrides=providers.overrides(None))
    nomination = Nomination(
        cik=second_issuer.CIK2,
        name=second_issuer.NAME2,
        sec_sic="5200",
        rationale="Its annual report describes a coatings manufacturer.",
        evidence_accession=second_issuer.TENK2,
        evidence_url="https://www.sec.gov/Archives/edgar/data/9990003/000999000326000010/syn-20251231.htm",
        evidence_quote="A synthetic passage that describes the manufacture of coatings.",
        reviewer="cii-operator",
        date="2026-11-28",
    )
    not_at_sec = dataclasses.replace(nomination, cik="0009990099")
    plan = bootstrap.BootstrapPlan(index_id=scenario.INDEX_ID)
    events: list[dict[str, Any]] = []
    try:
        report = bootstrap.run_bootstrap(
            app, plan, seed_ciks=settings.discovery_seed_ciks, progress=events.append,
            nominations=(nomination, not_at_sec),
        )
        # a nomination that SEC does not know is reported, never silently dropped
        assert report.nominated == 1
        assert [e for e in report.errors if e.startswith("nomination")] == ["nomination 0009990099: SEC_HTTP_404:not_found"]
        assert events[0]["event"] == "nominations_applied"
        assert (events[0]["listed"], events[0]["added"], events[0]["failed"]) == (2, 1, 1)
        issuer = app.catalogue_repo.get_issuer(second_issuer.ISSUER2_ID)
        assert issuer is not None and issuer.discovery_presence is DiscoveryPresence.nominated
        # the nomination is not an approval: the rules send the issuer to review
        assert issuer.classification is IndustryClassification.review_required
        decision = app.catalogue_repo.get_decision(issuer.current_decision_id)  # type: ignore[arg-type]
        assert decision is not None and "NOMINATED" in decision.reason_codes
        assert (report.discovered, report.evaluated, report.publishable) == (2, 2, 1)

        # the evidence-backed review decides; a rerun then publishes and indexes the issuer
        reviews = tmp_path / "reviews.csv"
        with reviews.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(REVIEW_COLUMNS), lineterminator="\n")
            writer.writeheader()
            writer.writerow(
                {
                    **dict.fromkeys(REVIEW_COLUMNS, ""),
                    "cik": second_issuer.CIK2,
                    "decision_classification": "adjacent",
                    "decision_business_category": "paints_coatings",
                    "rationale": nomination.rationale,
                    "evidence_note": f'SEC 10-K {second_issuer.TENK2}: "{nomination.evidence_quote}"',
                }
            )
        monkeypatch.setattr(bootstrap, "REVIEWS_FILE", reviews)
        again = bootstrap.run_bootstrap(
            app, plan, seed_ciks=settings.discovery_seed_ciks, progress=lambda _event: None,
            nominations=(nomination,),
        )
        assert again.errors == [] and again.publishable == 2
        issuer = app.catalogue_repo.get_issuer(second_issuer.ISSUER2_ID)
        assert issuer is not None and issuer.discovery_presence is DiscoveryPresence.nominated
        assert (issuer.classification, issuer.business_category) == (
            IndustryClassification.adjacent, BusinessCategory.paints_coatings,
        )
        tenk2 = app.filings.get_filing(second_issuer.TENK2)
        assert tenk2.stage_status.index is StageStatus.succeeded  # searchable

        # a third run does not nominate again, so the manual decision is not reopened
        third = bootstrap.run_bootstrap(
            app, plan, seed_ciks=settings.discovery_seed_ciks, progress=lambda _event: None,
            nominations=(nomination,),
        )
        assert third.errors == [] and third.publishable == 2
        assert app.catalogue_repo.get_issuer(second_issuer.ISSUER2_ID).classification is IndustryClassification.adjacent  # type: ignore[union-attr]
    finally:
        app.close()


def test_the_index_is_not_built_without_the_dense_unit_budget(tmp_path: Path) -> None:
    # Building without the budget/tokenizer would store permanently unprocessable plans (D06).
    providers = scenario.providers(tmp_path, candidate_ciks=())
    settings = scenario.settings(
        tmp_path / "work",
        extra={"CII_DISCOVERY_SEED_CIKS": scenario.CIK, "CII_DENSE_UNIT_TOKEN_BUDGET": ""},
    )
    app = build_application(settings, overrides=providers.overrides(None))
    try:
        report = bootstrap.run_bootstrap(
            app, bootstrap.BootstrapPlan(), seed_ciks=settings.discovery_seed_ciks,
            progress=lambda _event: None,
        )
        assert report.filings_ingested == 1
        assert report.index_status is None
        assert any("Dense-unit planning" in error for error in report.errors)
    finally:
        app.close()


def test_the_bootstrap_status_page_answers_the_platform_health_check() -> None:
    state = BootstrapState()
    state.add({"event": "discovery_started"})
    assert route(state, "/_stcore/health") == (200, b"ok", "text/plain; charset=utf-8")
    status, body, content_type = route(state, "/bootstrap/status?x=1")
    assert (status, content_type) == (200, "application/json")
    snapshot = json.loads(body)
    assert snapshot["phase"] == "starting"
    assert snapshot["events"] == [{"event": "discovery_started"}]
    assert route(state, "/")[0] == 200
    assert route(state, "/anything-else")[0] == 404
