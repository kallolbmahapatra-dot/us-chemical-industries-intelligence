"""UI-06 regression tests: paging, catalogue cache and presentation correctness.

Synthetic fakes only (no network): services that repeat or shift pages, a catalogue whose snapshot changes or
fails, a refreshed catalogue that no longer lists a selected issuer, calculation inputs in non-dollar units, and
the corpus-window defaults when no catalogue date is reported.
"""

from __future__ import annotations

import contextlib
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from streamlit.testing.v1 import AppTest

from app.components.state import MAX_PAGES, fetch_all
from cii.app_services.bundle import build_services
from cii.contracts.app_views import CatalogueSearch, FilingSearch, Page
from cii.contracts.enums import PublishedTier
from cii.contracts.ids import issuer_id_for
from tests.conftest import REPO_ROOT
from tests.e2e.test_answer_rendering import texts
from tests.e2e.test_service_degradation import Wrap, _raise

MAIN = str(REPO_ROOT / "app" / "main.py")
MERIDIAN = issuer_id_for("0099000101")
AURORA = issuer_id_for("0099000102")


def _app(bundle=None) -> AppTest:
    at = AppTest.from_file(MAIN, default_timeout=60)
    if bundle is not None:
        at.session_state["cii.services"] = bundle
    at.run()
    assert not at.exception, at.exception
    return at


def _page(items, total, page, size=3):
    return Page(items=items, total=total, page=page, page_size=size)


# ------------------------------------------------------------------------------- multi-page retrieval
def test_fetch_all_stops_on_a_repeated_page_and_never_duplicates_rows():
    calls = []

    def ignores_page(n):  # a service that ignores the page parameter
        calls.append(n)
        return _page(["a", "b", "c"], total=9, page=1)

    listing = fetch_all(ignores_page, key=str)
    assert listing.items == ["a", "b", "c"]  # used to be a, b, c, a, b, c, a, b, c
    assert calls == [1, 2] and listing.truncated and listing.stop_reason == "repeated"


def test_fetch_all_drops_rows_repeated_across_shifted_pages():
    pages = {1: ["a", "b", "c"], 2: ["c", "d", "e"], 3: ["f"]}  # a row moved between requests
    listing = fetch_all(lambda n: _page(pages[n], total=6, page=n), key=str)
    assert listing.items == ["a", "b", "c", "d", "e", "f"] and not listing.truncated


def test_fetch_all_reports_a_service_that_returns_fewer_rows_than_its_total():
    pages = {1: ["a", "b", "c"], 2: []}
    listing = fetch_all(lambda n: _page(pages[n], total=8, page=n), key=str)
    assert listing.items == ["a", "b", "c"] and listing.truncated and listing.stop_reason == "short"


def test_fetch_all_keeps_the_bound_reason():
    listing = fetch_all(lambda n: _page([n], total=10**9, page=n, size=1), key=str)
    assert len(listing.items) == MAX_PAGES and listing.stop_reason == "bounded"


class RepeatingCatalogue:
    """Catalogue search that ignores `page` and serves the first 4 rows every time."""

    def __init__(self, inner) -> None:
        self._inner = inner

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def search(self, q):
        full = self._inner.search(q.model_copy(update={"page": 1, "page_size": 200}))
        return Page(items=full.items[:4], total=full.total, page=1, page_size=4)


def test_catalogue_with_a_repeating_service_shows_unique_rows_and_says_why():
    base = build_services()
    at = _app(replace(base, catalogue=RepeatingCatalogue(base.catalogue)))
    at.switch_page("pages/1_catalogue.py").run()
    assert not at.exception, at.exception
    rows = at.dataframe[0].value
    assert len(rows) == 4 and rows["CIK"].is_unique  # used to list 16 rows, every one four times
    metric = {m.label: m.value for m in at.metric}
    assert metric["Issuers shown"] == "4"  # the KPI counts the rows shown, not the service's total
    caption = " ".join(c.value for c in at.caption)
    assert "repeated rows it had already sent" in caption and "4 of 15" in caption


def test_sources_heading_does_not_show_a_total_above_a_truncated_list(no_network):
    from tests.e2e.test_paging import _bundle

    total = build_services().lineage.list_filings(FilingSearch(page_size=200)).total
    at = _app(_bundle(filing_page_size=3))
    at.switch_page("pages/5_sources.py").run()
    shown = 3 * MAX_PAGES
    assert any(m.value == f"### Filings · {shown:,} of {total:,}" for m in at.markdown)
    assert not any(m.value == f"### Filings · {total}" for m in at.markdown)


def test_truncated_catalogue_kpi_counts_the_rows_shown(no_network):
    from tests.e2e.test_paging import SmallPages

    base = build_services()
    at = _app(replace(base, catalogue=SmallPages(base.catalogue, "search", 1)))
    import app.components.state as state_mod

    old = state_mod.MAX_PAGES
    state_mod.MAX_PAGES = 5
    try:
        at.switch_page("pages/1_catalogue.py").run()
    finally:
        state_mod.MAX_PAGES = old
    assert not at.exception, at.exception
    metric = {m.label: m.value for m in at.metric}
    assert metric["Issuers shown"] == "5"
    assert "Showing the first 5 of 15 matching issuers" in " ".join(c.value for c in at.caption)


# ------------------------------------------------------------------------------- catalogue cache
def test_catalogue_failure_is_requested_and_reported_once_per_run(no_network):
    base = build_services()
    calls = {"n": 0}

    def search(q):
        calls["n"] += 1
        raise RuntimeError("catalogue down")

    at = _app(replace(base, catalogue=Wrap(base.catalogue, search=search)))
    assert calls["n"] == 1  # used to be 7 requests in one run of the research page
    assert sum("company catalogue is unavailable" in e.value for e in at.error) == 1  # used to be 7 boxes
    at.run()  # an immediate rerun: no new request, the failure is still reported once
    assert calls["n"] == 1
    assert sum("company catalogue is unavailable" in e.value for e in at.error) == 1
    at.session_state["cii.catalogue_failed_at"] = 0.0  # the retry interval has passed
    at.run()
    assert calls["n"] == 2


def test_catalogue_index_reloads_when_the_catalogue_snapshot_changes(no_network):
    base = build_services()
    status, catalogue = Wrap(base.status), Wrap(base.catalogue)
    at = _app(replace(base, status=status, catalogue=catalogue))
    at.multiselect(key="cii-ctx-picker").set_value([MERIDIAN]).run()
    first = base.status.system_status()

    def renamed(q):
        page = base.catalogue.search(q)
        items = [
            e.model_copy(update={"issuer": e.issuer.model_copy(update={"name": "Meridian Renamed Corp."})})
            if e.issuer.issuer_id == MERIDIAN
            else e
            for e in page.items
        ]
        return page.model_copy(update={"items": items})

    catalogue._overrides["search"] = renamed
    at.run()
    assert "Meridian Renamed Corp." not in texts(at)  # same snapshot: the cached index is still valid (J §11)
    status._overrides["system_status"] = lambda: first.model_copy(
        update={"catalogue_as_of": datetime(2026, 11, 24, 9, 0, tzinfo=UTC)}
    )
    at.session_state["cii.catalogue_snapshot_memo"] = None  # the snapshot is re-checked every few seconds
    at.run()
    assert not at.exception, at.exception
    assert "Meridian Renamed Corp." in texts(at)  # a newer snapshot invalidates it before the five-minute TTL


def test_failed_catalogue_refresh_keeps_the_last_index_and_says_it_may_be_out_of_date(no_network):
    base = build_services()
    catalogue = Wrap(base.catalogue)
    at = _app(replace(base, catalogue=catalogue))
    at.multiselect(key="cii-ctx-picker").set_value([MERIDIAN]).run()
    calls = {"n": 0}

    def down(q):
        calls["n"] += 1
        raise RuntimeError("catalogue down")

    catalogue._overrides["search"] = down
    at.session_state["cii.catalogue_index_at"] = 0.0  # the five-minute TTL has expired
    at.run()
    assert not at.exception, at.exception
    text = texts(at)
    assert "Meridian Polymers Corp." in text  # the last good index is kept
    assert "may be out of date" in text
    first = calls["n"]
    at.session_state["cii.catalogue_failed_at"] = 0.0  # the short retry interval has passed
    at.run()
    assert calls["n"] == first + 1  # retried after seconds, not only after another five minutes


# ------------------------------------------------------------------------------- issuers missing from the catalogue
class Without:
    """Catalogue that no longer lists the given issuers (e.g. removed or reclassified in a refresh)."""

    def __init__(self, inner, *gone) -> None:
        self._inner, self.gone = inner, set(gone)

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def search(self, q):
        page = self._inner.search(q)
        items = [e for e in page.items if e.issuer.issuer_id not in self.gone]
        return page.model_copy(update={"items": items, "total": page.total - (len(page.items) - len(items))})

    def profile(self, issuer_id):
        return self._inner.profile(issuer_id)


def _missing_app() -> AppTest:
    base = build_services()
    catalogue = Without(base.catalogue)
    at = _app(replace(base, catalogue=catalogue))
    at.multiselect(key="cii-ctx-picker").set_value([MERIDIAN, AURORA]).run()
    catalogue.gone.add(AURORA)
    at.session_state["cii.catalogue_index_at"] = 0.0  # next run refreshes the catalogue
    at.run()
    assert not at.exception, at.exception
    return at


def test_selected_issuer_missing_from_a_refreshed_catalogue_is_reported(no_network):
    at = _missing_app()
    text = texts(at)
    assert "Halvorsen Specialty Chemicals Inc. is no longer listed in the company catalogue" in text
    assert list(at.session_state["cii.session_state"].selected_issuer_ids) == [MERIDIAN, AURORA]  # kept


def _rail_app() -> None:
    import streamlit as st

    from app.components.shell import _rail_selection  # the rail's selection block (page links need st.navigation)

    with st.sidebar:
        _rail_selection()


_RAIL_STATE = (
    "cii.services",
    "cii.session_id",
    "cii.session_state",
    "cii.catalogue_index",
    "cii.catalogue_index_at",
    "cii.catalogue_index_snapshot",
    "cii.catalogue_index_complete",
    "cii.catalogue_known_names",
    "cii.catalogue_unavailable",
    "cii.catalogue_failure",
    "cii.catalogue_failed_at",
)


def _rail_text(at: AppTest) -> str:
    """Render the navigation rail with the session state of ``at`` (AppTest renders the rail, which lives in
    app/main.py, only on an app's first run)."""
    rail = AppTest.from_function(_rail_app, default_timeout=60)
    for k in _RAIL_STATE:
        with contextlib.suppress(KeyError):
            rail.session_state[k] = at.session_state[k]
    rail.run()
    assert not rail.exception, rail.exception
    return "\n".join([m.value for m in rail.sidebar.markdown] + [c.value for c in rail.sidebar.caption])


def test_rail_counts_selected_issuers_the_catalogue_no_longer_lists(no_network):
    text = _rail_text(_missing_app())
    assert "Selected companies** · 2/5" in text  # used to read 1/5: the unlisted issuer vanished from the count
    assert "Halvorsen Specialty Chemicals Inc. is no longer listed" in text


def test_rail_does_not_show_an_empty_selection_when_the_catalogue_fails(no_network):
    base = build_services()
    catalogue = Wrap(base.catalogue)
    at = _app(replace(base, catalogue=catalogue))
    at.multiselect(key="cii-ctx-picker").set_value([MERIDIAN, AURORA]).run()
    at.session_state["cii.catalogue_index"] = None
    catalogue._overrides["search"] = _raise(RuntimeError("catalogue down"))
    at.run()
    text = _rail_text(at)
    assert "None selected" not in text and "Selected companies** · 2/5" in text
    assert "cannot be shown because the company catalogue is unavailable" in text


def test_missing_issuer_can_be_removed_explicitly(no_network):
    at = _missing_app()
    at.button(key="cii-remove-unlisted").click().run()
    assert not at.exception, at.exception
    assert list(at.session_state["cii.session_state"].selected_issuer_ids) == [MERIDIAN]
    assert "no longer listed" not in texts(at)


def test_picker_change_keeps_selected_issuers_the_catalogue_no_longer_lists(no_network):
    at = _missing_app()
    other = issuer_id_for("0099000104")
    at.multiselect(key="cii-ctx-picker").set_value([MERIDIAN, other]).run()
    assert not at.exception, at.exception
    # used to drop the unlisted issuer silently when the picker (which cannot show it) was changed
    assert set(at.session_state["cii.session_state"].selected_issuer_ids) == {MERIDIAN, other, AURORA}


@pytest.mark.parametrize("page", ["pages/5_sources.py", "pages/4_financials.py", "pages/6_comparison.py"])
def test_pages_survive_a_selected_issuer_missing_from_the_catalogue(no_network, page):
    at = _missing_app()
    at.switch_page(page).run()
    assert not at.exception, at.exception  # Sources raised: default value not among the options


def test_issuer_details_do_not_call_an_issuer_removed_while_the_catalogue_is_down(no_network):
    base = build_services()
    catalogue = Wrap(base.catalogue)
    at = _app(replace(base, catalogue=catalogue))
    at.session_state["cii.issuer_detail"] = AURORA
    at.session_state["cii.catalogue_index"] = None
    catalogue._overrides["search"] = _raise(RuntimeError("catalogue down"))
    at.switch_page("pages/2_issuer.py").run()
    assert not at.exception, at.exception
    text = texts(at)
    assert "no longer listed" not in text and "while the company catalogue is unavailable" in text


def test_issuer_details_explain_an_issuer_no_longer_listed(no_network):
    at = _missing_app()
    at.session_state["cii.issuer_detail"] = AURORA
    at.switch_page("pages/2_issuer.py").run()
    assert not at.exception, at.exception
    assert "Halvorsen Specialty Chemicals Inc. is no longer listed in the company catalogue" in texts(at)


# ------------------------------------------------------------------------------- dollar signs
def _input_table_app() -> None:
    from decimal import Decimal

    from app.components.evidence import render_calculation
    from cii.app_services.bundle import build_services
    from cii.contracts.calc import CalculationRequest
    from cii.contracts.facts import PeriodSpec
    from cii.contracts.ids import issuer_id_for

    b = build_services()
    r = b.finance.calculate(
        CalculationRequest(
            metric_id="gross_margin_fy", issuer_id=issuer_id_for("0099000101"), period=PeriodSpec(kind="latest_fy")
        )
    )
    rev, cost = r.trace.inputs
    shares = rev.model_copy(
        update={"fact": rev.fact.model_copy(update={"unit": "shares", "value_numeric": Decimal("152400000")})}
    )
    per_share = cost.model_copy(
        update={"fact": cost.fact.model_copy(update={"unit": "USD/shares", "value_numeric": Decimal("2.37")})}
    )
    trace = r.trace.model_copy(update={"inputs": [rev, shares, per_share]})
    render_calculation(
        r.model_copy(update={"trace": trace}), issuer_name="Meridian", metric=None, demo=True, key="t", show_trace=False
    )


def test_calculation_inputs_show_a_dollar_sign_only_for_dollar_values(no_network):
    at = AppTest.from_function(_input_table_app)
    at.run()
    assert not at.exception, at.exception
    table = next(m.value for m in at.markdown if m.value.startswith("| Input |"))
    rows = table.split("\n")[2:]
    assert "\\$6,420.5M" in rows[0]  # US dollars, escaped like every other value in Markdown
    assert "152.4M shares" in rows[1] and "$" not in rows[1]  # used to read "$152.4M"
    assert "\\$2.37 per share" in rows[2]  # used to read "$0.0M"


def test_usd_input_formatting_is_unchanged():
    from app.components.evidence import fmt_fact_value

    assert fmt_fact_value(Decimal("6420500000"), "USD") == "$6,420.5M"
    assert fmt_fact_value(Decimal("-12300000"), "USD") == "−$12.3M"
    assert fmt_fact_value(Decimal("0.25"), "pure") == "0.25"
    assert fmt_fact_value(Decimal("1234.5"), "EUR") == "1,234.5 EUR"
    assert fmt_fact_value(None, "USD") == "—"


# ------------------------------------------------------------------------------- corpus window
def test_corpus_window_end_never_comes_from_the_wall_clock(no_network):
    from app.components.context_panel import PROVISIONAL_CORPUS_DAYS

    base = build_services()
    at = _app(replace(base, status=None))  # no catalogue date reported (F §2.10 alone)
    entries = base.catalogue.search(
        CatalogueSearch(include_foreign_domiciled=True, include_inactive=True, tiers=list(PublishedTier), page_size=200)
    ).items
    newest = max(e.last_success_at for e in entries if e.last_success_at)
    rng = at.date_input(key="cii-ctx-dates").value
    assert rng[1] == newest.date()  # used to be date.today()
    assert (rng[1] - rng[0]).days == PROVISIONAL_CORPUS_DAYS - 1


def test_without_any_catalogue_date_no_default_date_range_is_invented(no_network):
    base = build_services()
    at = _app(replace(base, status=None, catalogue=Wrap(base.catalogue, search=_raise(RuntimeError("down")))))
    assert not at.exception, at.exception
    assert at.date_input(key="cii-ctx-dates").value == ()
    assert "no default filing-date range is applied" in texts(at)


def test_fiscal_year_options_cover_the_whole_provisional_window():
    from app.components.context_panel import window_fiscal_years

    # 1,825 dates ending 2026-11-23 start on 2021-11-24: six fiscal-year labels, not the last four only
    assert window_fiscal_years((date(2021, 11, 24), date(2026, 11, 23))) == [2026, 2025, 2024, 2023, 2022, 2021]
    assert window_fiscal_years((date(2021, 11, 24), date(2026, 11, 23)), [2019]) == [
        2026,
        2025,
        2024,
        2023,
        2022,
        2021,
        2019,
    ]
    assert window_fiscal_years(None, [2024]) == [2024]  # unknown window: only years already saved


def test_date_filter_help_calls_the_window_provisional(no_network):
    at = _app()
    help_text = " ".join(str(d.proto.help) for d in at.date_input)
    assert "provisional" in help_text and "five-year corpus window" not in help_text
