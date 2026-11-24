"""AppTest coverage for interactions that previously had no tests (state, navigation, empty and stale states)."""

from __future__ import annotations

from streamlit.testing.v1 import AppTest

from cii.contracts.ids import issuer_id_for
from tests.conftest import REPO_ROOT

MAIN = str(REPO_ROOT / "app" / "main.py")
MERIDIAN, HALVORSEN = issuer_id_for("0099000101"), issuer_id_for("0099000102")


def _app() -> AppTest:
    at = AppTest.from_file(MAIN, default_timeout=60)
    at.run()
    assert not at.exception, at.exception
    return at


def _texts(at) -> str:
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption] + [i.value for i in at.info]
    return " ".join(parts) + " " + " ".join(w.value for w in at.warning)


def _session(at):
    bundle = at.session_state["cii.services"]
    return bundle.research_history.get_session(at.session_state["cii.session_id"])


def test_remove_company_from_its_card(no_network):
    at = _app()
    at.multiselect(key="cii-ctx-picker").set_value([MERIDIAN, HALVORSEN]).run()
    remove = next(b for b in at.button if b.label == "Remove Meridian Polymers Corp. from the selection")
    remove.click().run()
    assert not at.exception, at.exception
    assert at.multiselect(key="cii-ctx-picker").value == [HALVORSEN]
    assert _session(at).selected_issuer_ids == [HALVORSEN]


def test_picker_hints_reflect_selection_size(no_network):
    at = _app()
    assert "No company selected" in _texts(at)
    at.multiselect(key="cii-ctx-picker").set_value([MERIDIAN]).run()
    assert "add another company" in _texts(at)


def test_inspector_filters_reach_the_research_service(no_network):
    at = _app()
    at.pills(key="cii-ctx-years").set_value([2025]).run()
    at.toggle(key="cii-ctx-amend").set_value(False).run()
    assert not at.exception, at.exception
    filters = _session(at).filters
    assert filters.fiscal_years == [2025]
    assert filters.include_amendments is False
    # the widgets re-render from the service state, not from stale widget state
    assert at.pills(key="cii-ctx-years").value == [2025]
    assert at.toggle(key="cii-ctx-amend").value is False


def test_reopen_answer_from_history(no_network):
    at = _app()
    at.multiselect(key="cii-ctx-picker").set_value([MERIDIAN]).run()
    at.chat_input(key="cii-composer").set_value("What raw-material and energy-cost risks are identified?").run()
    at.button(key="cii-hdr-new").click().run()
    assert "What would you like to research?" in _texts(at)
    at.switch_page("pages/7_history.py").run()
    at.button(key="hist-open-0").click().run()
    assert not at.exception, at.exception
    text = _texts(at)
    assert "reopened" in text
    assert "Reopened from session history" in text  # the trail says progress was not recorded, rather than faking it


def test_issuer_page_without_selection_explains_next_step(no_network):
    at = _app()
    at.switch_page("pages/2_issuer.py").run()
    assert not at.exception, at.exception
    assert "Choose an issuer in the Company catalogue" in _texts(at)


def test_comparison_needs_two_companies(no_network):
    at = _app()
    at.multiselect(key="cii-ctx-picker").set_value([MERIDIAN]).run()
    at.switch_page("pages/6_comparison.py").run()
    assert "Select at least two companies" in _texts(at)
    assert at.button(key="cmp-run").disabled


def test_financial_results_flag_changed_inputs(no_network):
    at = _app()
    at.multiselect(key="cii-ctx-picker").set_value([MERIDIAN, HALVORSEN]).run()
    at.switch_page("pages/4_financials.py").run()
    at.button(key="fin-run").click().run()
    assert "inputs changed" not in _texts(at)
    at.segmented_control(key="fin-kind").set_value("latest_quarter").run()
    assert not at.exception, at.exception
    assert "inputs changed since these results were calculated" in _texts(at)


def test_period_options_derive_from_catalogue_date(no_network):
    at = _app()
    at.multiselect(key="cii-ctx-picker").set_value([MERIDIAN]).run()
    at.switch_page("pages/4_financials.py").run()
    at.segmented_control(key="fin-kind").set_value("fiscal_year").run()
    years = at.selectbox(key="fin-fy").options
    assert years == ["FY2026", "FY2025", "FY2024", "FY2023"]  # demo catalogue date is 2026-11-23


def test_catalogue_empty_state(no_network):
    at = _app()
    at.switch_page("pages/1_catalogue.py").run()
    at.text_input(key="cat-q").set_value("no such issuer zzz").run()
    assert not at.exception, at.exception
    assert "No issuers match these filters" in _texts(at)


# ------------------------------------------------------------------------------- UI-03: inspector filters
def _set_filters(at, **changes):
    from cii.contracts.app_views import QueryFilters

    bundle = at.session_state["cii.services"]
    sid = at.session_state["cii.session_id"]
    current = bundle.research_history.get_session(sid)
    bundle.research.update_selection(sid, list(current.selected_issuer_ids), QueryFilters(**changes))
    at.run()
    assert not at.exception, at.exception


def test_saved_date_range_outside_the_window_does_not_break_the_inspector(no_network):
    from datetime import date

    at = _app()
    _set_filters(at, filing_date_from=date(2015, 1, 1))  # used to raise StreamlitValueBelowMinError
    assert at.date_input(key="cii-ctx-dates").value[0] == date(2015, 1, 1)  # shown as applied, not clamped


def test_ui_filter_change_keeps_service_fields_and_saved_years(no_network):
    from cii.contracts.enums import FormFamily

    at = _app()
    _set_filters(at, form_families=[FormFamily.TEN_K], fiscal_years=[2019])
    assert "Form types limited to 10-K" in _texts(at)  # not editable here, but visible
    assert "FY2019" in at.pills(key="cii-ctx-years").options  # a saved year is offered, not hidden
    at.toggle(key="cii-ctx-amend").set_value(False).run()
    assert not at.exception, at.exception
    filters = _session(at).filters
    assert filters.include_amendments is False
    assert filters.form_families == [FormFamily.TEN_K]  # used to be reset to None by any UI change
    assert filters.fiscal_years == [2019]  # used to be dropped because the pills did not show it


def test_sources_fiscal_years_follow_the_catalogue_date(no_network):
    from dataclasses import replace
    from datetime import UTC, datetime

    from cii.app_services.bundle import build_services

    class LaterCatalogue:
        def __init__(self, inner) -> None:
            self._inner = inner

        def __getattr__(self, name):
            return getattr(self._inner, name)

        def system_status(self):
            return self._inner.system_status().model_copy(
                update={"catalogue_as_of": datetime(2030, 1, 15, 12, 0, tzinfo=UTC)}
            )

    base = build_services()
    at = AppTest.from_file(MAIN, default_timeout=60)
    at.session_state["cii.services"] = replace(base, status=LaterCatalogue(base.status))
    at.run()
    at.switch_page("pages/5_sources.py").run()
    assert not at.exception, at.exception
    # UI-03: derived from the catalogue date, not hard-coded. UI-06: every year the provisional 1,825-day window
    # (2025-01-17 → 2030-01-15) touches, not only the last four.
    assert at.multiselect(key="src-years").options == ["FY2030", "FY2029", "FY2028", "FY2027", "FY2026", "FY2025"]


# ------------------------------------------------------------------------------- UI-03 / UI-DEF-09 cache expiry
def test_catalogue_index_refreshes_after_the_j11_ttl(no_network):
    from dataclasses import replace

    from app.components.state import CATALOGUE_TTL_S
    from cii.app_services.bundle import build_services
    from cii.contracts.app_views import Page

    class Renaming:
        name = "Meridian Polymers Corp."

        def __init__(self, inner) -> None:
            self._inner = inner

        def __getattr__(self, attr):
            return getattr(self._inner, attr)

        def search(self, q):
            page = self._inner.search(q)
            items = [
                e.model_copy(update={"issuer": e.issuer.model_copy(update={"name": self.name})})
                if e.issuer.issuer_id == MERIDIAN
                else e
                for e in page.items
            ]
            return Page(items=items, total=page.total, page=page.page, page_size=page.page_size)

    base = build_services()
    catalogue = Renaming(base.catalogue)
    at = AppTest.from_file(MAIN, default_timeout=60)
    at.session_state["cii.services"] = replace(base, catalogue=catalogue)
    at.run()
    at.multiselect(key="cii-ctx-picker").set_value([MERIDIAN]).run()
    catalogue.name = "Meridian Polymers Holdings"  # an availability batch changed the catalogue row
    at.run()
    assert "Meridian Polymers Holdings" not in _texts(at)  # within the TTL the cached index is used
    at.session_state["cii.catalogue_index_at"] -= CATALOGUE_TTL_S + 1
    at.run()
    assert not at.exception, at.exception
    assert "Meridian Polymers Holdings" in _texts(at)  # used to stay on the first load for the whole session
