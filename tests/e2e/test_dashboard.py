"""Dashboard: real numbers from the API, unavailable stays unavailable, nothing is invented."""

from __future__ import annotations

import pytest

from tests.ui_support import all_text, goto, html_text


@pytest.fixture
def app(app):
    """The dashboard is a data page behind the assistant (the landing page), so every test opens it first."""
    return goto(app, "dashboard")


def _metrics(app) -> dict[str, str]:
    return {m.label: m.value for m in app.metric}


def test_catalogue_counts_come_from_the_api(app, env):
    html = html_text(app)
    dash = env.client.get_dashboard().data.catalogue
    for label, measure in (("Discovered issuers", dash.total_discovered), ("Research-ready", dash.research_ready), ("Partial", dash.partial), ("Unavailable", dash.unavailable)):
        assert label.upper() in html.upper() or label in html
        assert f">{measure.value}<" in html
    assert ">28<" in html and ">18<" in html and ">8<" in html


def test_unavailable_measures_are_shown_as_unavailable_not_zero(app):
    assert _metrics(app)["Failed"] == "Unavailable"
    failed = next(m for m in app.metric if m.label == "Failed")
    assert failed.help == "Failure counts are not instrumented yet."
    assert _metrics(app)["Questions"] == "143"


def test_freshness_and_ingestion_are_visible(app):
    text = all_text(app)
    assert "Latest catalogue refresh" in text and "Latest ingestion activity" in text and "Data generated" in text
    assert {"Running", "Queued", "Failed (24 h)"} <= set(_metrics(app))


def test_latest_filings_table_has_eight_rows_newest_first(app):
    latest = next(df for df in app.dataframe if "Accession" in df.value.columns)
    assert len(latest.value) == 8
    assert list(latest.value["Filed"]) == sorted(latest.value["Filed"], reverse=True)


def test_provider_health_distinguishes_not_checked_from_healthy(app):
    text = all_text(app)
    html = html_text(app)
    assert "Not checked" in html and "Operational" in html and "Degraded" in html
    assert "has not been probed" in text


def test_activity_chart_and_table_view_exist(app):
    assert app.get("vega_lite_chart")
    assert any(e.label == "Table view" for e in app.expander)


def test_backend_failure_shows_a_friendly_panel_and_retry(env):
    from app.api.errors import ApiConnectionError
    from tests.ui_support import make_client, new_app

    client, _, _ = make_client(faults={"getDashboard": lambda: ApiConnectionError("The CII service could not be reached. Check that the backend is running, then try again.")})
    at = new_app(client)
    at.run()
    at.switch_page("views/dashboard.py").run()
    assert not at.exception
    assert any("The dashboard is unavailable" in e.value for e in at.error)
    assert at.button(key="cii-dash-retry")


def test_eligible_ingested_and_searchable_companies_are_shown_separately(app, env):
    html = html_text(app)
    dash = env.client.get_dashboard().data.catalogue
    for label, measure in (("Eligible companies", dash.eligible), ("Ingested", dash.ingested), ("Searchable", dash.searchable)):
        assert label.upper() in html.upper()
        assert measure.value is not None and f">{measure.value}<" in html
    # each step is a subset of the one before it
    assert dash.total_discovered.value >= dash.eligible.value >= dash.ingested.value >= dash.searchable.value


def test_the_universe_row_and_the_tier_row_are_both_shown_in_phone_ready_containers(app):
    """The chat-first redesign and the coverage counters were developed apart; the dashboard keeps both."""
    from tests.helpers import REPO_ROOT

    html = html_text(app).upper()
    for label in (
        "Discovered issuers", "Eligible companies", "Ingested", "Searchable",  # the company universe, step by step
        "Research-ready", "Partial (tier B)", "Unavailable (tier C)", "Review required",  # the availability tiers
    ):
        assert label.upper() in html, label
    source = (REPO_ROOT / "app" / "views" / "dashboard.py").read_text(encoding="utf-8")
    css = (REPO_ROOT / "app" / "theme" / "components.css").read_text(encoding="utf-8")
    assert 'st.container(key=f"cii-tiles-{name}")' in source  # each row is wrapped for the two-across phone layout
    assert '[class*="st-key-cii-tiles-"] [data-testid="stColumn"]' in css
