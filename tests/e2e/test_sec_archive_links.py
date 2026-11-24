"""UI-04 acceptance tests: SEC citation links are validated against the filing's archive CIK.

The cited issuer's CIK and the filing's archive CIK are different things for a co-registrant (joint) filing (N §2,
H §8.2 V4). `Citation` carries no archive CIK (UI-GAP-06), so the UI takes it from filing metadata — the answer's
own calculation ``FilingRef``s and the filing registry (P-UI-04) — and shows a link only when that archive CIK is
established, agrees everywhere, and the URLs validate against it. A citation that failed validation never links.
All fixtures are synthetic; no network connection is made (``no_network``).
"""

from __future__ import annotations

from datetime import date

import pytest
from streamlit.testing.v1 import AppTest

from cii.app_services.bundle import build_services
from cii.contracts.app_views import CatalogueSearch, ServiceMode
from cii.contracts.calc import CalculationRequest
from cii.contracts.citations import CitationValidation
from cii.contracts.enums import CitationValidationStatus, ErrorCode
from cii.contracts.facts import PeriodSpec
from cii.contracts.filing import FilingRef
from cii.contracts.ids import filing_id_for, issuer_id_for
from cii.contracts.issuer import IssuerRef
from tests.conftest import REPO_ROOT
from tests.e2e.test_answer_rendering import (
    ACC,
    CO_REGISTRANT,
    DOC_URL,
    INDEX_URL,
    Registry,
    _link_urls,
    ask,
    citation,
    envelope,
    texts,
)

# User-facing texts (literal, so the tests also pin the wording users see).
LINK_FAILED = "SEC link failed validation and is not shown."
LINK_NO_ARCHIVE_CIK = "SEC link not shown: the filing's archive CIK is not established by the filing metadata"
LINK_CITATION_FAILED = "SEC links are not shown because this citation failed validation."

PARENT = IssuerRef(issuer_id=issuer_id_for("0001751788"), cik="0001751788", name="Parent Chemical Corp.")
PARENT_ARCHIVE = "0001751788"


def _ref(archive_cik: str | None, *, accession: str = ACC, urls: bool = False) -> FilingRef:
    """Filing metadata for ``accession``. Without URLs by default, so that in an answer only the citation itself
    can produce link buttons (the calculation trace renders its own FilingRef links)."""
    return FilingRef(
        filing_id=filing_id_for(accession),
        accession_number=accession,
        form="10-Q",
        filing_date=date(2026, 10, 24),
        report_date=date(2026, 9, 30),
        archive_cik=archive_cik,
        sec_primary_document_url=DOC_URL if urls else None,
        sec_filing_index_url=INDEX_URL if urls else None,
    )


def _calc_with_basis(ref: FilingRef):
    """A demo calculation whose basis filing is ``ref`` (filing metadata carried inside the answer)."""
    bundle = build_services()
    iid = bundle.catalogue.search(CatalogueSearch(text="MRDP")).items[0].issuer.issuer_id
    req = CalculationRequest(metric_id="current_ratio", issuer_id=iid, period=PeriodSpec(kind="latest_fy"))
    return bundle.finance.calculate(req).model_copy(update={"citations": [ref]})


def _live(env, **changes) -> AppTest:
    return ask(env, mode=ServiceMode.LIVE, **changes)


# ------------------------------------------------------------------------------------------ valid filings
def test_valid_issuer_filing_links_when_registry_confirms_its_archive_cik(no_network):
    at = _live(
        envelope(citations=[citation().model_copy(update={"issuer": PARENT})]),
        lineage=Registry({ACC: [PARENT_ARCHIVE]}),
    )
    assert _link_urls(at) == [DOC_URL, INDEX_URL]
    assert LINK_FAILED not in texts(at) and LINK_NO_ARCHIVE_CIK not in texts(at)


def test_valid_co_registrant_filing_links_with_the_parent_archive_cik(no_network):
    # Cited issuer CIK 0000029915, archive folder 1751788: valid for every filer of the joint filing.
    at = _live(envelope(), lineage=Registry({ACC: [PARENT_ARCHIVE]}))
    assert _link_urls(at) == [DOC_URL, INDEX_URL]


def test_co_registrant_archive_cik_from_the_answers_calculation_filing_ref(no_network):
    env = envelope(calculations=[_calc_with_basis(_ref(PARENT_ARCHIVE))])
    at = _live(env, lineage=None)  # no registry: the answer's own FilingRef establishes the archive CIK
    assert _link_urls(at) == [DOC_URL, INDEX_URL]


def test_several_registry_rows_agreeing_on_the_archive_cik_still_link(no_network):
    at = _live(envelope(), lineage=Registry({ACC: [PARENT_ARCHIVE, PARENT_ARCHIVE, None]}))
    assert _link_urls(at) == [DOC_URL, INDEX_URL]


# ------------------------------------------------------------------------------------------ incorrect archive CIK
def test_incorrect_archive_cik_withholds_the_link(no_network):
    # Metadata says the archive folder is the co-registrant's own CIK; the URLs point to 1751788: not shown.
    at = _live(envelope(), lineage=Registry({ACC: [CO_REGISTRANT.cik]}))
    assert _link_urls(at) == []
    assert LINK_FAILED in texts(at)


def test_conflicting_archive_ciks_withhold_the_link(no_network):
    env = envelope(calculations=[_calc_with_basis(_ref(PARENT_ARCHIVE))])
    at = _live(env, lineage=Registry({ACC: [CO_REGISTRANT.cik]}))
    assert _link_urls(at) == []
    assert LINK_NO_ARCHIVE_CIK in texts(at)


# ------------------------------------------------------------------------------------------ missing archive CIK
@pytest.mark.parametrize(
    "lineage",
    [None, Registry({}), Registry({ACC: [None]}), Registry({ACC: [PARENT_ARCHIVE]}, fail=True)],
    ids=["no-registry", "unknown-accession", "archive-cik-unverified", "registry-error"],
)
def test_missing_archive_cik_withholds_the_link(no_network, lineage):
    at = _live(envelope(), lineage=lineage)
    assert _link_urls(at) == []
    text = texts(at)
    assert LINK_NO_ARCHIVE_CIK in text
    assert "Finding" in text and "Sources · 1" in text  # the answer itself still renders


def test_missing_archive_cik_shows_no_disabled_demo_buttons_either(no_network):
    at = ask(envelope(), lineage=None)
    assert [b.label for b in at.button if b.label in ("Open on SEC.gov", "Filing index")] == []
    assert LINK_NO_ARCHIVE_CIK in texts(at)


def test_registry_lookup_is_cached_across_reruns(no_network):
    reg = Registry({ACC: [PARENT_ARCHIVE]})
    at = _live(envelope(), lineage=reg)
    calls = reg.calls
    at.run()
    assert reg.calls == calls and _link_urls(at) == [DOC_URL, INDEX_URL]


# ------------------------------------------------------------------------------------------ malformed values
@pytest.mark.parametrize(
    "doc_url",
    [
        DOC_URL.replace("000175178826000147", "00017517882600014"),  # 17 digits
        DOC_URL.replace("000175178826000147", "0001751788260001x7"),  # not digits
        DOC_URL.replace("000175178826000147", "0001751788-26-000147"),  # dashed form in the path
    ],
    ids=["short", "letters", "dashed"],
)
def test_malformed_accession_in_the_url_is_not_linked(no_network, doc_url):
    at = _live(envelope(citations=[citation(doc_url=doc_url)]), lineage=Registry({ACC: [PARENT_ARCHIVE]}))
    assert _link_urls(at) == []
    assert LINK_FAILED in texts(at)


@pytest.mark.parametrize("bad", ["1751788", "00017517880", "000175178X", " 0001751788"])
def test_malformed_archive_cik_from_metadata_is_never_trusted(no_network, bad):
    at = _live(envelope(), lineage=Registry({ACC: [bad]}))
    assert not at.exception
    assert _link_urls(at) == []
    assert LINK_NO_ARCHIVE_CIK in texts(at)


def test_archive_cik_for_rejects_malformed_and_conflicting_metadata():
    from app.components.evidence import archive_cik_for

    good = _ref(PARENT_ARCHIVE)
    assert archive_cik_for(ACC, [good], {}) == PARENT_ARCHIVE
    assert archive_cik_for(ACC, [], {ACC: [PARENT_ARCHIVE]}) == PARENT_ARCHIVE
    assert archive_cik_for(ACC, [good], {ACC: [PARENT_ARCHIVE]}) == PARENT_ARCHIVE
    assert archive_cik_for(ACC, [good], {ACC: ["0000029915"]}) is None  # conflict
    assert archive_cik_for(ACC, [_ref(None)], {}) is None  # unverified
    assert archive_cik_for(ACC, [], {ACC: ["1751788"]}) is None  # not 10 digits
    assert archive_cik_for("0001751788-26-00014", [good], {}) is None  # malformed accession
    assert archive_cik_for(None, [good], {}) is None
    assert archive_cik_for(ACC, [_ref(PARENT_ARCHIVE, accession="0001751788-26-000148")], {}) is None  # other filing


# ------------------------------------------------------------------------------------------ failed validation
def _failed(c, errors=(ErrorCode.CITATION_TEXT_HASH_MISMATCH,)):
    return c.model_copy(
        update={
            "validation": CitationValidation(
                status=CitationValidationStatus.INVALID, checks={"text_hash": False}, errors=list(errors)
            )
        }
    )


@pytest.mark.parametrize("mode", [ServiceMode.LIVE, ServiceMode.DEMO])
def test_citation_marked_failed_validation_never_links(no_network, mode):
    at = ask(envelope(citations=[_failed(citation())]), mode=mode, lineage=Registry({ACC: [PARENT_ARCHIVE]}))
    assert _link_urls(at) == []
    assert [b.label for b in at.button if b.label in ("Open on SEC.gov", "Filing index")] == []
    text = texts(at)
    assert LINK_CITATION_FAILED in text
    assert any(m.value.startswith(":red-badge[:material/gpp_bad: Failed validation]") for m in at.markdown)


def test_weak_support_citation_keeps_its_validated_link(no_network):
    weak = citation().model_copy(
        update={"validation": CitationValidation(status=CitationValidationStatus.WEAK_SUPPORT, checks={}, errors=[])}
    )
    at = _live(envelope(citations=[weak]), lineage=Registry({ACC: [PARENT_ARCHIVE]}))
    assert _link_urls(at) == [DOC_URL, INDEX_URL]


# ------------------------------------------------------------------------------------------ FilingRef paths
def _filing_ref_app() -> None:
    from datetime import date

    from app.components.evidence import _filing_line
    from cii.contracts.filing import FilingRef
    from cii.contracts.ids import filing_id_for

    acc = "0001751788-26-000147"
    base = "https://www.sec.gov/Archives/edgar/data/1751788/000175178826000147/"
    ref = FilingRef(
        filing_id=filing_id_for(acc),
        accession_number=acc,
        form="10-Q",
        filing_date=date(2026, 10, 24),
        report_date=date(2026, 9, 30),
        archive_cik=None,  # inconsistent metadata: URLs present although the archive CIK is unverified
        sec_primary_document_url=base + "dow-20260930.htm",
        sec_filing_index_url=base + acc + "-index.htm",
    )
    _filing_line(ref, demo=False, key="unverified")


def test_filing_ref_without_archive_cik_is_not_linked(no_network):
    at = AppTest.from_function(_filing_ref_app)
    at.run()
    assert not at.exception, at.exception
    assert _link_urls(at) == []
    assert any(LINK_NO_ARCHIVE_CIK in c.value for c in at.caption)


def test_demo_answers_still_offer_their_validated_links(no_network):
    """The demo registry supplies every demo filing's archive CIK, so demo citations keep their (disabled) links."""
    at = AppTest.from_file(str(REPO_ROOT / "app" / "main.py"), default_timeout=60)
    at.run()
    at.segmented_control(key="cii-ctx-scope").set_value("industry").run()
    at.chat_input(key="cii-composer").set_value(
        "Which issuers disclose restructuring or cost-reduction programs?"
    ).run()
    assert not at.exception, at.exception
    assert any(b.label == "Open on SEC.gov" and b.disabled for b in at.button)
    assert LINK_NO_ARCHIVE_CIK not in texts(at) and LINK_FAILED not in texts(at)
