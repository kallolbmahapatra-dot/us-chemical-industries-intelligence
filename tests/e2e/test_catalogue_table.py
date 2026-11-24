"""UI-03 regression tests for the company catalogue: filters shown equal filters applied (UI-DEF-05) and the
results table states amendments and domicile as J §3.2 specifies (UI-DEF-12)."""

from __future__ import annotations

from dataclasses import replace
from typing import ClassVar

from streamlit.testing.v1 import AppTest

from cii.app_services.bundle import build_services
from cii.contracts.app_views import CatalogueSearch, Page
from cii.contracts.enums import ExchangeListingStatus, IndustryClassification, PublishedTier
from cii.contracts.ids import issuer_id_for
from tests.conftest import REPO_ROOT

MAIN = str(REPO_ROOT / "app" / "main.py")
MERIDIAN, HALVORSEN, CALDER = (issuer_id_for(c) for c in ("0099000101", "0099000102", "0099000103"))


def _catalogue(bundle=None) -> AppTest:
    at = AppTest.from_file(MAIN, default_timeout=60)
    if bundle is not None:
        at.session_state["cii.services"] = bundle
    at.run()
    at.switch_page("pages/1_catalogue.py").run()
    assert not at.exception, at.exception
    return at


def _shown(at: AppTest) -> str:
    return next(m.value for m in at.metric if m.label == "Issuers shown")


def _texts(at: AppTest) -> str:
    return " ".join(m.value for m in at.markdown)


def test_emptied_filters_show_no_rows_and_say_why(no_network):
    at = _catalogue()
    assert _shown(at) == "15"  # J §3.1 defaults: Core + Adjacent, Tier A + B
    at.multiselect(key="cat-class").set_value([]).run()
    assert not at.exception, at.exception
    assert _shown(at) == "0"  # used to silently fall back to Core only (9 rows) while the widget was empty
    assert "Category has no value selected" in _texts(at)
    assert not at.dataframe
    at.multiselect(key="cat-tier").set_value([]).run()
    assert _shown(at) == "0"  # used to fall back to Tier A only (7 rows)
    assert "Category and Availability tier have no value selected" in _texts(at)
    at.multiselect(key="cat-class").set_value([IndustryClassification.CORE, IndustryClassification.ADJACENT]).run()
    at.multiselect(key="cat-tier").set_value([PublishedTier.A]).run()
    expected = build_services().catalogue.search(
        CatalogueSearch(
            classifications=[IndustryClassification.CORE, IndustryClassification.ADJACENT], tiers=[PublishedTier.A]
        )
    )
    assert _shown(at) == str(expected.total)  # exactly what the widgets say: Core + Adjacent, Tier A


class EditedCatalogue:
    """Demo catalogue with a few entries edited to exercise unknown domicile and amendment counts."""

    EDITS: ClassVar[dict] = {
        MERIDIAN: {"us_domiciled": None},
        HALVORSEN: {
            "us_domiciled": False,
            "incorporation_jurisdiction": "Ireland",
            "exchange_listing_status": ExchangeListingStatus.NOT_LISTED,
        },
        CALDER: {"tenk_count": 1, "tenk_amendment_count": 1, "tenq_count": 3, "tenq_amendment_count": 2},
    }

    def __init__(self, inner) -> None:
        self._inner = inner

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def search(self, q):
        page = self._inner.search(q)
        items = [e.model_copy(update=self.EDITS.get(e.issuer.issuer_id, {})) for e in page.items]
        return Page(items=items, total=page.total, page=page.page, page_size=page.page_size)


def test_table_shows_amendments_separately_and_unknown_domicile_as_unknown(no_network):
    base = build_services()
    at = _catalogue(replace(base, catalogue=EditedCatalogue(base.catalogue)))
    at.toggle(key="cat-foreign").set_value(True).run()
    df = at.dataframe[0].value
    assert {"10-K", "10-K/A", "10-Q", "10-Q/A"} <= set(df.columns)
    rows = {r["CIK"]: r for r in df.to_dict("records")}
    assert rows["0099000101"]["Domicile"] == "Unknown"  # used to read "Incorporated in … · US-listed"
    assert rows["0099000102"]["Domicile"] == "Incorporated in Ireland"  # not listed: no "US-listed"
    calder = rows["0099000103"]
    assert (calder["10-K"], calder["10-K/A"], calder["10-Q"], calder["10-Q/A"]) == (1, 1, 3, 2)
    listed_foreign = [r for r in rows.values() if str(r["Domicile"]).endswith("· US-listed")]
    assert listed_foreign  # foreign and exchange-listed issuers of the demo set keep the "US-listed" label
