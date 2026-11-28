"""The operator bootstrap runs the whole pipeline over the offline synthetic world.

Discovery from the seed universe, availability (Company Facts -> facts), ingestion of the latest
10-K, and a serving index created, built, verified and activated -- the same sequence as the
full-application test, through ``cii.cli.bootstrap.run_bootstrap``. Nothing leaves the process:
SEC is a MockTransport, Qdrant and the embedding model are fakes.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from cii.app_services.composition import build_application
from cii.cli import bootstrap
from cii.config import ConfigurationError
from cii.contracts.enums import FormFamily, IndexStatus, StageStatus
from cii.deploy.bootstrap_role import BootstrapState, route
from tests.e2e_offline import scenario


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
