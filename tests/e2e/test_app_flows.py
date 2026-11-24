"""End-to-end smoke flows with Streamlit AppTest (N §2 'E2E smoke'), run with all network access blocked."""

from __future__ import annotations

import pytest
from streamlit.testing.v1 import AppTest

from cii.contracts.ids import issuer_id_for
from tests.conftest import REPO_ROOT

MAIN = str(REPO_ROOT / "app" / "main.py")
PAGES = [
    "pages/1_catalogue.py",
    "pages/3_research.py",
    "pages/4_financials.py",
    "pages/5_sources.py",
    "pages/6_comparison.py",
    "pages/7_history.py",
    "pages/8_settings.py",
    "pages/2_issuer.py",
]


@pytest.fixture
def at(no_network):
    app = AppTest.from_file(MAIN, default_timeout=60)
    app.run()
    assert not app.exception, app.exception
    return app


def _texts(app) -> str:
    return " ".join(m.value for m in app.markdown) + " " + " ".join(c.value for c in app.caption)


def _select(app, *tickers):
    """Select companies in the inspector picker; options are labels 'Name · TICKER · CIK 0099…'."""
    picker = app.multiselect(key="cii-ctx-picker")
    labels = [o for o in picker.options if any(f"· {t}-DEMO ·" in o for t in tickers)]
    assert len(labels) == len(tickers), labels
    picker.set_value([issuer_id_for(label.rsplit("CIK ", 1)[1]) for label in labels]).run()
    assert not app.exception, app.exception
    return labels


def test_research_page_renders_with_demo_labels_and_disabled_composer(at, no_network):
    text = _texts(at)
    assert "Demo mode" in text and "Not investment advice" in text
    assert at.chat_input(key="cii-composer").disabled  # no research-ready company selected
    assert not no_network


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders_without_exception(at, page, no_network):
    at.switch_page(page).run()
    assert not at.exception, at.exception
    assert "Factual analysis of SEC filings. Not investment advice." in _texts(at)
    assert not no_network


def test_select_company_and_ask_cited_question(at):
    _select(at, "MRDP")
    assert not at.chat_input(key="cii-composer").disabled
    at.chat_input(key="cii-composer").set_value("What raw-material and energy-cost risks are identified?").run()
    assert not at.exception, at.exception
    text = _texts(at)
    assert "Findings" in text or "FINDINGS" in text.upper()
    assert "Sources · " in text
    assert "Verified" in text
    assert "Synthetic demo" in text
    # SEC links are disabled for synthetic filings, with an explanation.
    sec_buttons = [b for b in at.button if b.label == "Open on SEC.gov"]
    assert sec_buttons and all(b.disabled for b in sec_buttons)


def test_refusal_offers_no_retry(at):
    # UI-DEF-17: a policy refusal is deterministic, so Retry (a new run that spends quota) is not offered.
    _select(at, "MRDP")
    at.chat_input(key="cii-composer").set_value("Should I buy this chemical company's shares today?").run()
    assert not at.exception
    assert "cannot recommend buying" in _texts(at)
    assert not any(b.label == "Retry" for b in at.button)


def test_industry_scope_enables_composer_without_selection(at):
    at.segmented_control(key="cii-ctx-scope").set_value("industry").run()
    assert not at.chat_input(key="cii-composer").disabled
    at.chat_input(key="cii-composer").set_value(
        "Which issuers disclose restructuring or cost-reduction programs?"
    ).run()
    assert not at.exception
    assert "12 of 14 research-ready issuers" in _texts(at)


def test_suggestion_cards_ask_questions(at):
    _select(at, "MRDP", "HSCI")
    at.button(key="cii-sugg-btn-1").click().run()  # gross-margin example question
    assert not at.exception
    assert "Gross margin, fiscal year" in _texts(at)
    assert "Calculation trace" in [e.label for e in at.expander]


def test_new_research_clears_conversation_but_keeps_selection(at):
    _select(at, "MRDP")
    at.chat_input(key="cii-composer").set_value("What can CII do?").run()
    at.button(key="cii-hdr-new").click().run()
    assert "What would you like to research?" in _texts(at)
    assert len(at.multiselect(key="cii-ctx-picker").value) == 1


def test_inspector_toggle(at):
    at.button(key="cii-hdr-ctx").click().run()
    assert not [m for m in at.multiselect if m.key == "cii-ctx-picker"]
    at.button(key="cii-hdr-ctx").click().run()
    assert [m for m in at.multiselect if m.key == "cii-ctx-picker"]


def test_catalogue_search_and_filters(at):
    at.switch_page("pages/1_catalogue.py").run()
    at.text_input(key="cat-q").set_value("Meridian Resins").run()  # former name
    assert not at.exception
    assert any("Issuers shown" in m.label and m.value == "1" for m in at.metric)
    at.text_input(key="cat-q").set_value("").run()
    at.toggle(key="cat-foreign").set_value(True).run()
    assert any(m.label == "Issuers shown" and m.value == "16" for m in at.metric)


def test_financial_analysis_flow(at):
    _select(at, "MRDP", "CBMI")
    at.switch_page("pages/4_financials.py").run()
    at.button(key="fin-run").click().run()
    assert not at.exception, at.exception
    text = _texts(at)
    assert "21.4%" in text
    assert "Not computable" in text  # Calder Bay has no cost of revenue
    assert any(b.label == "Download CSV" for b in at.get("download_button"))


def test_comparison_flow(at):
    _select(at, "MRDP", "HSCI", "AAGX")
    at.switch_page("pages/6_comparison.py").run()
    at.button(key="cmp-run").click().run()
    assert not at.exception, at.exception
    text = _texts(at)
    assert "Non-comparability" in text or "NON-COMPARABILITY" in text.upper()
    assert "not meaningful" in text  # Ashgrove's negative equity
    assert "Fiscal years end on different dates" in text


def test_simulated_outage_disables_chat_with_explanation(at):
    at.switch_page("pages/8_settings.py").run()
    at.toggle(key="set-sim-model").set_value(True).run()
    at.switch_page("pages/3_research.py").run()
    composer = at.chat_input(key="cii-composer")
    assert composer.disabled
    assert "model endpoint is unavailable" in composer.placeholder
    at.switch_page("pages/4_financials.py").run()
    assert not at.exception


def test_history_records_questions(at):
    _select(at, "MRDP")
    at.chat_input(key="cii-composer").set_value("Which companies are research-ready?").run()
    at.switch_page("pages/7_history.py").run()
    text = _texts(at)
    assert "Which companies are research-ready?" in text and "demo-" in text


def test_sources_page_lists_lineage(at):
    _select(at, "MRDP")
    at.switch_page("pages/5_sources.py").run()
    assert not at.exception
    assert "Filings · " in _texts(at)


def test_reduce_motion_preference(at):
    at.switch_page("pages/8_settings.py").run()
    at.toggle(key="set-motion").set_value(True).run()
    assert not at.exception
    assert at.session_state["cii.reduce_motion"] is True  # main.py passes it to inject_theme on every run
