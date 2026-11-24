"""UI-03 / UI-DEF-08: lists are not silently truncated after the first page.

The fake services serve small pages (their own page size, as a live service may cap it), so the demo dataset
spans several pages: every row must be listed, counted, selectable and openable.
"""

from __future__ import annotations

from dataclasses import replace

from streamlit.testing.v1 import AppTest

from cii.app_services.bundle import build_services
from cii.contracts.app_views import CatalogueSearch, FilingSearch, Page
from cii.contracts.enums import PublishedTier
from tests.conftest import REPO_ROOT

MAIN = str(REPO_ROOT / "app" / "main.py")


class SmallPages:
    """Serves `list_method` results in pages of `size` rows, whatever page size the caller asked for."""

    def __init__(self, inner, method: str, size: int) -> None:
        self._inner, self._method, self._size = inner, method, size

    def __getattr__(self, name):
        if name != self._method:
            return getattr(self._inner, name)

        def paged(q):
            method, rows, n = getattr(self._inner, name), [], 1
            while True:  # every row of the inner service (itself limited to 200 rows per page)
                inner = method(q.model_copy(update={"page": n, "page_size": 200}))
                rows += inner.items
                if not inner.items or len(rows) >= inner.total:
                    break
                n += 1
            start = (q.page - 1) * self._size
            return Page(items=rows[start : start + self._size], total=inner.total, page=q.page, page_size=self._size)

        return paged


def _bundle(filing_page_size: int = 5):
    base = build_services()
    return replace(
        base,
        catalogue=SmallPages(base.catalogue, "search", 4),
        lineage=SmallPages(base.lineage, "list_filings", filing_page_size),
    )


def _app(bundle) -> AppTest:
    at = AppTest.from_file(MAIN, default_timeout=60)
    at.session_state["cii.services"] = bundle
    at.run()
    assert not at.exception, at.exception
    return at


def test_catalogue_lists_and_counts_every_page(no_network):
    reference = build_services().catalogue.search(CatalogueSearch(page_size=200))
    at = _app(_bundle())
    at.switch_page("pages/1_catalogue.py").run()
    assert not at.exception, at.exception
    assert len(at.dataframe[0].value) == reference.total == 15  # was: the first page only (4 rows)
    metric = {m.label: m.value for m in at.metric}
    assert metric["Issuers shown"] == "15"
    assert metric["Research-ready"] == str(sum(e.chat_enabled for e in reference.items))
    assert metric["Partial (Tier B)"] == str(sum(e.published_tier == PublishedTier.B for e in reference.items))


def test_issuer_beyond_the_first_page_is_selectable_and_openable(no_network):
    reference = build_services().catalogue.search(
        CatalogueSearch(include_foreign_domiciled=True, include_inactive=True, page_size=200)
    )
    last = [e for e in reference.items if e.selectable][-1]  # far beyond the first page of 4
    at = _app(_bundle())
    at.multiselect(key="cii-ctx-picker").set_value([last.issuer.issuer_id]).run()
    assert not at.exception, at.exception
    assert at.multiselect(key="cii-ctx-picker").value == [last.issuer.issuer_id]  # stays in the rail and picker
    at.session_state["cii.issuer_detail"] = last.issuer.issuer_id
    at.switch_page("pages/2_issuer.py").run()
    assert not at.exception, at.exception
    assert any(t.value == last.issuer.name for t in at.title)


def test_sources_lists_every_filing_page(no_network):
    reference = build_services().lineage.list_filings(FilingSearch(page_size=200))
    at = _app(_bundle())
    at.switch_page("pages/5_sources.py").run()
    assert not at.exception, at.exception
    assert len(at.dataframe[0].value) == reference.total  # was: the first page only, under a larger total
    assert "Showing the first" not in " ".join(c.value for c in at.caption)


def test_sources_says_when_the_paging_bound_stops_early(no_network):
    from app.components.state import MAX_PAGES

    reference = build_services().lineage.list_filings(FilingSearch(page_size=200))
    at = _app(_bundle(filing_page_size=3))  # 207 filings need 69 pages of 3: more than the bound
    at.switch_page("pages/5_sources.py").run()
    assert not at.exception, at.exception
    assert len(at.dataframe[0].value) == 3 * MAX_PAGES < reference.total
    assert f"Showing the first {3 * MAX_PAGES:,} of {reference.total:,} filings" in " ".join(
        c.value for c in at.caption
    )


def test_fetch_all_is_bounded():
    from app.components.state import MAX_PAGES, fetch_all

    calls = []

    def endless(n: int) -> Page[int]:
        calls.append(n)
        return Page(items=[n], total=10**9, page=n, page_size=1)

    listing = fetch_all(endless)
    assert len(calls) == MAX_PAGES and listing.truncated and listing.total == 10**9
