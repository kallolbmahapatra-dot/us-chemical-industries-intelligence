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
from cii.contracts.errors import CIIError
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


def test_the_stages_are_separate_and_activation_needs_an_explicit_verified_index(tmp_path: Path) -> None:
    """ADR-0019 §3: corpus, index build/verify and activation are separately gated. Building leaves
    the serving index unchanged; activation needs the index named explicitly and a passing
    re-verification of a matching dense generation."""
    providers = scenario.providers(tmp_path, candidate_ciks=())
    settings = scenario.settings(tmp_path / "work", extra={"CII_DISCOVERY_SEED_CIKS": scenario.CIK})
    app = build_application(settings, overrides=providers.overrides(None))
    events: list[dict[str, Any]] = []
    try:
        corpus = bootstrap.run_bootstrap(
            app, bootstrap.BootstrapPlan(index_id=scenario.INDEX_ID, build_index=False),
            seed_ciks=settings.discovery_seed_ciks, progress=events.append,
        )
        assert corpus.errors == [] and corpus.filings_ingested == 1 and corpus.index_status is None
        assert not any(e["event"].startswith("index_") for e in events)

        built = bootstrap.run_bootstrap(
            app, bootstrap.BootstrapPlan(index_id=scenario.INDEX_ID, index_only=True, activate=False),
            seed_ciks=(), progress=events.append,
        )
        assert built.errors == [] and built.index_status == "ready_not_activated"
        service = app.index_service
        assert service is not None
        with pytest.raises(CIIError):
            service.serving_index()  # nothing serves yet: building did not activate
        manifest = service.dense_config(scenario.INDEX_ID)
        assert manifest.generation == 2 and manifest.token_budget == settings.dense_unit_token_budget

        with pytest.raises(bootstrap.ActivationRefused) as refused:
            bootstrap.activate_verified_index(app, scenario.INDEX_ID, confirm="", progress=events.append)
        assert refused.value.reason == "not_confirmed"
        with pytest.raises(bootstrap.ActivationRefused):
            bootstrap.activate_verified_index(app, scenario.INDEX_ID, confirm="c2_v1_e9", progress=events.append)

        result = bootstrap.activate_verified_index(
            app, scenario.INDEX_ID, confirm=scenario.INDEX_ID, progress=events.append
        )
        assert result["index_id"] == scenario.INDEX_ID and result["serving"] is True
        assert service.serving_index().index_id == scenario.INDEX_ID
    finally:
        app.close()


def test_an_index_id_that_disagrees_with_the_dense_generation_is_refused(tmp_path: Path) -> None:
    providers = scenario.providers(tmp_path, candidate_ciks=())
    settings = scenario.settings(tmp_path / "work", extra={"CII_DISCOVERY_SEED_CIKS": scenario.CIK})
    app = build_application(settings, overrides=providers.overrides(None))
    try:
        with pytest.raises(ConfigurationError, match="does not name dense generation e2"):
            bootstrap.run_bootstrap(
                app, bootstrap.BootstrapPlan(index_id="c2_v1_e1"),
                seed_ciks=settings.discovery_seed_ciks, progress=lambda _e: None,
            )
    finally:
        app.close()


@pytest.mark.parametrize("stage", ["", "all", "build"])
def test_the_bootstrap_role_does_nothing_without_an_explicit_known_stage(stage: str) -> None:
    from cii.deploy import bootstrap_role

    state = BootstrapState()
    bootstrap_role._work({"CII_BOOTSTRAP_STAGE": stage}, state)
    snapshot = state.snapshot()
    assert snapshot["phase"] == "failed" and "CII_BOOTSTRAP_STAGE" in snapshot["error"]
    assert [e["event"] for e in snapshot["events"]] == ["bootstrap_refused"]


def test_platform_limits_are_read_without_side_effects(tmp_path: Path) -> None:
    from cii.deploy.bootstrap_role import platform_limits

    limits = platform_limits(str(tmp_path))
    assert limits["temp_dir"] == str(tmp_path) and limits["temp_free_bytes"] > 0
    assert set(limits) >= {"cgroup_memory_max", "cgroup_cpu_max", "mem_total_bytes", "cpu_count"}


def test_activation_refuses_an_index_whose_build_was_cut_short(tmp_path: Path) -> None:
    """Review finding 2026-11-30: an index stage interrupted after create and enqueue verified as
    'ok' with 0 points and could be activated. Activation now refuses incomplete or empty builds."""
    providers = scenario.providers(tmp_path, candidate_ciks=())
    settings = scenario.settings(tmp_path / "work", extra={"CII_DISCOVERY_SEED_CIKS": scenario.CIK})
    app = build_application(settings, overrides=providers.overrides(None))
    try:
        bootstrap.run_bootstrap(
            app, bootstrap.BootstrapPlan(index_id=scenario.INDEX_ID, build_index=False),
            seed_ciks=settings.discovery_seed_ciks, progress=lambda _e: None,
        )
        service = app.index_service
        assert service is not None and app.embedder is not None
        canary = app.embedder.embed([bootstrap.CANARY_TEXT], purpose="preflight")
        from cii.contracts.enums import IndexPurpose
        from cii.contracts.indexing import IndexSpec
        service.create_index(IndexSpec(
            index_id=scenario.INDEX_ID, purpose=IndexPurpose.serving, chunker_id=bootstrap.DEFAULT_CHUNKER_ID,
            embedding_model_id=settings.iit_embedding_model, embedding_dim=canary.dimension,
            embedding_canary_hash=bootstrap.canary_hash(canary.vectors[0]), lexical_config=bootstrap.LEXICAL_CONFIG,
        ))
        selected = [f for _c, f in bootstrap.ingested_publishable_filings(app, bootstrap.BootstrapPlan())]
        assert service.enqueue_work_items(scenario.INDEX_ID, selected) > 0  # queued, never built
        assert service.verify(scenario.INDEX_ID).point_count == 0
        assert service.get_index(scenario.INDEX_ID).status is not IndexStatus.ready
        with pytest.raises(bootstrap.ActivationRefused) as refused:
            bootstrap.activate_verified_index(
                app, scenario.INDEX_ID, confirm=scenario.INDEX_ID, progress=lambda _e: None,
                expected_filing_ids=selected,
            )
        assert refused.value.reason == "build_incomplete"
        with pytest.raises(CIIError):
            service.serving_index()
    finally:
        app.close()


def test_switching_the_serving_index_clears_indexed_status_it_does_not_cover(tmp_path: Path) -> None:
    """Review finding 2026-11-30: filings indexed only for the previous serving index stayed
    'indexed' after another index was activated (issuers research-ready with nothing to retrieve)."""
    from cii.contracts.enums import PipelineStage
    from cii.contracts.filing import ProcessingVersions

    providers = scenario.providers(tmp_path, candidate_ciks=())
    settings = scenario.settings(tmp_path / "work", extra={"CII_DISCOVERY_SEED_CIKS": scenario.CIK})
    app = build_application(settings, overrides=providers.overrides(None))
    try:
        bootstrap.run_bootstrap(
            app, bootstrap.BootstrapPlan(index_id=scenario.INDEX_ID),
            seed_ciks=settings.discovery_seed_ciks, progress=lambda _e: None,
        )
        service = app.index_service
        assert service is not None
        # the 10-Q was indexed for an older serving index (as e1-only filings are in production)
        app.filings.set_stage_status(
            scenario.TENQ, PipelineStage.index, StageStatus.succeeded,
            versions=ProcessingVersions(parser=None, sectioner=None, chunkers=[], serving_index="c2_v1_e1"),
        )
        assert app.filings.get_filing(scenario.TENQ).stage_status.index is StageStatus.succeeded
        service.activate(scenario.INDEX_ID)
        assert app.filings.get_filing(scenario.TENQ).stage_status.index is StageStatus.pending
        assert app.filings.get_filing(scenario.TENK).stage_status.index is StageStatus.succeeded
    finally:
        app.close()


def test_the_probe_stage_reports_ranked_chunks_without_writing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Pre-activation retrieval check (2026-11-30): the probe queries the named index and the serving
    index with each query's issuer scope and reports chunk ids, issuers, expected-chunk hits and issuer
    correctness; it changes nothing."""
    import json as _json

    from cii.app_services import composition
    from cii.config import Settings
    from cii.deploy import bootstrap_role

    providers = scenario.providers(tmp_path, candidate_ciks=())
    settings = scenario.settings(tmp_path / "work", extra={"CII_DISCOVERY_SEED_CIKS": scenario.CIK})
    app = build_application(settings, overrides=providers.overrides(None))
    try:
        bootstrap.run_bootstrap(app, bootstrap.BootstrapPlan(index_id=scenario.INDEX_ID),
                                seed_ciks=settings.discovery_seed_ciks, progress=lambda _e: None)
        probe = tmp_path / "probe.json"
        probe.write_text(_json.dumps({"queries": [
            {"id": "q1", "query_text": "raw material and energy cost risks", "issuer_ciks": [scenario.CIK], "expected_chunk_ids": []}
        ]}), encoding="utf-8")
        monkeypatch.setattr(bootstrap_role, "PROBE_FILE", str(probe))
        monkeypatch.setattr(composition, "build_application", lambda _settings: dataclasses.replace(app, closers=[]))
        monkeypatch.setattr(Settings, "from_env", classmethod(lambda cls, env=None: settings))
        serving_before = app.index_service.serving_index().index_id  # type: ignore[union-attr]
        state = BootstrapState()
        summary = bootstrap_role._probe({}, state, scenario.INDEX_ID)
        row = summary["queries"][0]["by_index"][scenario.INDEX_ID]
        assert row["items"] and row["wrong_issuer"] == 0
        assert all(item["cik"] == scenario.CIK for item in row["items"])
        assert summary["totals"][scenario.INDEX_ID]["empty"] == 0
        assert app.index_service.serving_index().index_id == serving_before  # type: ignore[union-attr]
        assert [e["event"] for e in state.snapshot()["events"]] == ["probe_query", "probe_finished"]
    finally:
        app.close()


def test_the_committed_probe_queries_are_well_formed() -> None:
    import json as _json

    from cii.deploy import bootstrap_role

    queries = _json.loads((bootstrap.REPOSITORY_ROOT / bootstrap_role.PROBE_FILE).read_text(encoding="utf-8"))["queries"]
    assert len(queries) >= 11 and len({q["id"] for q in queries}) == len(queries)
    for q in queries:
        assert q["query_text"] and 1 <= len(q["issuer_ciks"]) <= 12
        assert all(len(c) == 10 and c.isdigit() for c in q["issuer_ciks"])
    assert sum(len(q["expected_chunk_ids"]) for q in queries) >= 50  # the verified live citations
