"""Issuer explorer: filters, ordered multi-select, the 12-issuer cap and the D-04 ordering, sidebar panel, navigation."""

from __future__ import annotations

import pytest

from app.api.mock import data
from tests.ui_support import all_text, cik_of, goto, html_text, pick_companies


@pytest.fixture
def explorer(app):
    return goto(app, "explorer")


def _table(at):
    return next(df.value for df in at.dataframe if "Company" in df.value.columns)


def _summary(at) -> str:
    return next(m.value for m in at.markdown if "issuers match" in m.value)


def test_default_view_is_us_domiciled_core_and_adjacent(explorer):
    t = _table(explorer)
    assert len(t) == 24 and "24** issuers match" in _summary(explorer) and "16** research-ready" in _summary(explorer)
    assert not t["Domicile"].str.contains("Incorporated in").any()
    assert set(t["Class"]) == {"Core", "Adjacent"}


def test_table_shows_every_required_column(explorer):
    cols = set(_table(explorer).columns)
    assert {"Company", "CIK", "Ticker (exchange)", "Category", "SIC", "Domicile", "Class", "Tier", "Research", "Last check", "Latest filing", "10-K", "10-Q", "8-K", "Selectable"} <= cols


def test_domicile_filter_includes_foreign_issuers(explorer):
    explorer.radio(key="cii-ex-dom").set_value("foreign").run()
    t = _table(explorer)
    assert len(t) == 2 and t["Domicile"].str.contains("Incorporated in .* · US-listed", regex=True).all()
    explorer.radio(key="cii-ex-dom").set_value("all").run()
    assert len(_table(explorer)) == 26


def test_classification_filter_can_include_review_required(explorer):
    explorer.radio(key="cii-ex-dom").set_value("all").run()
    explorer.multiselect(key="cii-ex-class").set_value(["core", "adjacent", "review_required"]).run()
    t = _table(explorer)
    assert len(t) == 28 and (t["Class"] == "Review required").sum() == 2
    assert all(v.startswith("No") for v in t.loc[t["Class"] == "Review required", "Selectable"])


def test_research_ready_toggle_and_tier_filter(explorer):
    explorer.toggle(key="cii-ex-ready").set_value(True).run()
    t = _table(explorer)
    assert len(t) == 16 and t["Research"].str.startswith("Ready").all()
    explorer.toggle(key="cii-ex-ready").set_value(False).run()
    explorer.multiselect(key="cii-ex-tier").set_value(["C"]).run()
    t = _table(explorer)
    assert len(t) == 2 and all("tier C" in v for v in t["Selectable"])


def test_search_by_name_ticker_and_cik(explorer):
    explorer.text_input(key="cii-ex-q").set_value("halcyon").run()
    assert list(_table(explorer)["Company"]) == ["Halcyon Specialty Chemicals (Demo)"]
    explorer.text_input(key="cii-ex-q").set_value("PNCB").run()
    assert list(_table(explorer)["CIK"]) == [cik_of("PNCB")]
    explorer.text_input(key="cii-ex-q").set_value(cik_of("MRDP")).run()
    assert len(_table(explorer)) == 1


def test_category_sic_and_filing_filters(explorer):
    explorer.multiselect(key="cii-ex-cat").set_value(["Paints & coatings"]).run()
    assert set(_table(explorer)["Category"]) == {"Paints & coatings"}
    explorer.multiselect(key="cii-ex-cat").set_value([]).run()
    explorer.multiselect(key="cii-ex-sic").set_value(["2851"]).run()
    assert set(_table(explorer)["SIC"]) == {"2851"}
    explorer.multiselect(key="cii-ex-sic").set_value([]).run()
    explorer.multiselect(key="cii-ex-forms").set_value(["10-Q"]).run()
    t = _table(explorer)
    assert len(t) >= 1 and (t["10-Q"] > 0).all()


def test_no_match_shows_an_empty_state_not_an_empty_table(explorer):
    explorer.text_input(key="cii-ex-q").set_value("zzzz-no-such-company").run()
    assert not [df for df in explorer.dataframe if "Company" in df.value.columns]
    assert "No issuers match these filters" in html_text(explorer)


def test_selection_preserves_the_order_the_user_chose(explorer):
    ciks = pick_companies(explorer, "PNCB", "MRDP", "HLCN")
    assert explorer.session_state["cii.selection"] == ciks
    t = _table(explorer)
    order = dict(zip(t["CIK"], t["Order"], strict=True))
    assert [order[c] for c in ciks] == ["1", "2", "3"]
    assert "3/5" in _summary(explorer)  # the backend's explicit-selection cap (contract 1.2.0)
    assert next(m.value for m in explorer.sidebar.markdown) == "**Selected companies** · 3/5"
    sidebar_html = " ".join(h.value for h in explorer.sidebar.get("html"))
    assert sidebar_html.index("Pinnacle") < sidebar_html.index("Meridian") < sidebar_html.index("Halcyon")


def test_removing_from_the_sidebar_updates_selection_and_picker(explorer):
    ciks = pick_companies(explorer, "MRDP", "HLCN")
    explorer.sidebar.button(key=f"cii-remove-{ciks[0]}").click().run()
    assert explorer.session_state["cii.selection"] == [ciks[1]]
    assert explorer.multiselect(key="cii-picker").value == [ciks[1]]
    explorer.sidebar.button(key="cii-clear-selection").click().run()
    assert explorer.session_state["cii.selection"] == []


def test_selection_is_capped_at_the_backend_limit_of_five(explorer):
    ready = [i.cik for i in data.all_issuer_summaries() if i.research_ready]
    picker = explorer.multiselect(key="cii-picker")
    picker.set_value(ready[:5]).run()
    assert len(explorer.session_state["cii.selection"]) == 5
    assert "Selection limit reached" in html_text(explorer)
    assert explorer.button(key="cii-ex-add-recent").disabled
    explorer.multiselect(key="cii-picker").set_value(ready[:5] + [ready[5]]).run()
    assert explorer.session_state["cii.selection"] == ready[:5]  # the 6th is not added; order is intact


def test_not_selectable_issuers_are_not_offered_in_the_picker(explorer):
    explorer.multiselect(key="cii-ex-tier").set_value(["C"]).run()
    assert explorer.multiselect(key="cii-picker").options == []  # tier C: no selectable issuer


def test_add_most_recent_applies_the_d04_order(explorer):
    first = pick_companies(explorer, "PNCB")
    explorer.button(key="cii-ex-add-recent").click().run()
    sel = explorer.session_state["cii.selection"]
    assert sel[0] == first[0] and len(sel) == 5
    added = [c for c in sel[1:]]
    summaries = {i.cik: i for i in data.all_issuer_summaries()}
    keys = [(-summaries[c].latest_qualifying_filing_date.toordinal(), c) for c in added]
    assert keys == sorted(keys)  # newest first, CIK ascending on ties
    assert all(summaries[c].research_ready for c in sel)


def test_selection_survives_filter_changes_and_page_switches(explorer):
    ciks = pick_companies(explorer, "HLCN", "MRDP")
    explorer.text_input(key="cii-ex-q").set_value("Lumen").run()
    assert explorer.session_state["cii.selection"] == ciks
    assert set(explorer.multiselect(key="cii-picker").value) == set(ciks)
    goto(explorer, "research")
    assert explorer.session_state["cii.selection"] == ciks
    assert "2/5" in next(m.value for m in explorer.sidebar.markdown)


def test_open_detail_switches_to_the_issuer_page(explorer):
    c = cik_of("MRDP")
    explorer.selectbox(key="cii-ex-open").set_value(c).run()
    explorer.button(key="cii-ex-open-btn").click().run()
    assert explorer.session_state["cii.issuer_cik"] == c


def test_how_the_order_is_decided_is_explained(explorer):
    pick_companies(explorer, "HLCN", "MRDP")
    exp = next(e for e in explorer.expander if e.label == "How the research order is decided")
    text = " ".join(m.value for m in exp.markdown) + " ".join(c.value for c in exp.caption)
    assert "ADR-0017 D-04" in text and "most recent qualifying filing date" in text and "CIK ascending" in text
    assert "Halcyon" in text and text.index("Halcyon") < text.index("Meridian")


def test_catalogue_failure_shows_an_error_and_does_not_crash():
    from app.api.errors import ApiTimeoutError
    from tests.ui_support import make_client, new_app

    client, _, _ = make_client(faults={"listIssuers": lambda: ApiTimeoutError("The CII service did not answer in time. Please try again.")})
    at = new_app(client)
    at.run()
    goto(at, "explorer")
    assert any("issuer catalogue is unavailable" in e.value for e in at.error)
    assert "did not answer in time" in all_text(at)
