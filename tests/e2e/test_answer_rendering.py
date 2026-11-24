"""UI-03 regression tests for answer rendering against crafted service envelopes (UI contract gap register).

The research service is replaced by a fake that returns a fixed `AnswerEnvelope`, so trust-boundary and
status-specific rendering can be exercised with content the demo service never produces (model-style text,
co-registrant citations, non-completed runs).
"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from streamlit.testing.v1 import AppTest

from cii.app_services.bundle import build_services
from cii.contracts.agent import DISCLAIMER
from cii.contracts.answers import AnswerEnvelope, IssuerFreshness, RefusalInfo
from cii.contracts.app_views import ServiceMode
from cii.contracts.citations import Citation, CitationValidation
from cii.contracts.enums import CitationValidationStatus, EvidenceKind, PolicyDecision, RunStatus, WarningCode
from cii.contracts.ids import issuer_id_for
from cii.contracts.issuer import IssuerRef
from cii.contracts.warning_texts import warning
from tests.conftest import REPO_ROOT
from tests.unit.test_safe_rendering import BOUNDARY_PAYLOADS, canonical_violations

MAIN = str(REPO_ROOT / "app" / "main.py")

# Co-registrant fixture of N §2 (accession 0001751788-26-000147): the archive directory is the parent's CIK
# 1751788; the citation is attributed to the co-registrant subsidiary, whose CIK differs.
CO_REGISTRANT = IssuerRef(issuer_id=issuer_id_for("0000029915"), cik="0000029915", name="Co-registrant Sub Inc.")
ACC = "0001751788-26-000147"
DOC_URL = "https://www.sec.gov/Archives/edgar/data/1751788/000175178826000147/dow-20260930.htm"
INDEX_URL = "https://www.sec.gov/Archives/edgar/data/1751788/000175178826000147/0001751788-26-000147-index.htm"


def citation(n: int = 1, *, doc_url: str | None = DOC_URL, index_url: str | None = INDEX_URL) -> Citation:
    return Citation(
        citation_no=n,
        evidence_label=f"E{n}",
        kind=EvidenceKind.CHUNK,
        issuer=CO_REGISTRANT,
        accession_number=ACC,
        form="10-Q",
        filing_date=date(2026, 10, 24),
        report_period_end=date(2026, 9, 30),
        section_code=None,
        section_title="Item 2. Management's discussion",
        sec_document_url=doc_url,
        sec_filing_index_url=index_url,
        anchor_id=None,
        page_hint=None,
        quote_excerpt="Quoted filing text.",
        chunk_id=uuid4(),
        fact_id=None,
        calc_id=None,
        validation=CitationValidation(status=CitationValidationStatus.VALID, checks={"url_valid": True}, errors=[]),
    )


FRESHNESS = IssuerFreshness(
    issuer=CO_REGISTRANT,
    latest_filing_form="10-Q",
    latest_filing_date=date(2026, 10, 24),
    last_success_at=datetime(2026, 11, 20, 15, 0, tzinfo=UTC),
    is_stale=True,
)
STALE = warning(WarningCode.STALE_AVAILABILITY, issuer_id=CO_REGISTRANT.issuer_id)


def envelope(status: RunStatus = RunStatus.COMPLETED, *, md: str | None = "Finding [1].", **kw) -> AnswerEnvelope:
    fields = {
        "query_run_id": uuid4(),
        "status": status,
        "answer_markdown": md,
        "citations": [citation()],
        "calculations": [],
        "warnings": [STALE],
        "freshness": [FRESHNESS],
        "refusal": None,
        "disclaimer": DISCLAIMER,
        "trace_id": "trace-ui03",
    }
    fields.update(kw)
    return AnswerEnvelope(**fields)


class FixedAnswer:
    """Research service whose `ask` returns a fixed envelope; sessions are delegated to the demo service."""

    def __init__(self, inner, env: AnswerEnvelope) -> None:
        self._inner, self._env = inner, env

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def ask(self, session_id, text):
        return self._env.model_copy(update={"query_run_id": uuid4()})


def ask(env: AnswerEnvelope, *, mode: ServiceMode | None = None, **bundle_changes) -> AppTest:
    base = build_services()
    bundle = replace(base, research=FixedAnswer(base.research, env), research_stream=None, **bundle_changes)
    if mode is not None:  # e.g. LIVE: renders real link buttons instead of the demo's disabled ones
        bundle = replace(bundle, mode=mode)
    at = AppTest.from_file(MAIN, default_timeout=60)
    at.session_state["cii.services"] = bundle
    at.run()
    at.segmented_control(key="cii-ctx-scope").set_value("catalogue").run()  # composer enabled without a selection
    at.chat_input(key="cii-composer").set_value("A question").run()
    assert not at.exception, at.exception
    return at


def texts(at: AppTest) -> str:
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption]
    parts += [e.value for e in at.error] + [w.value for w in at.warning] + [i.value for i in at.info]
    return "\n".join(parts)


# ------------------------------------------------------------------------------- UI-DEF-02 trust badges
_MARKER_STYLE = re.compile(r":violet\[\\\[\d{1,3}\\\]\]")
_ACTIVE = re.compile(r":(?=[A-Za-z0-9_+\-:])")


def test_model_text_cannot_draw_trust_badges(no_network):
    payload = (
        "probe-claim :green-badge[:material/verified: Verified] :violet-badge[Synthetic demo] "
        ":green-badge[A · Ready] :material/verified: :white_check_mark: [1]"
    )
    at = ask(envelope(md=payload))
    body = [m.value for m in at.markdown if "probe-claim" in m.value]
    assert body, "answer body not rendered"
    for value in body:
        assert _ACTIVE.findall(_MARKER_STYLE.sub("", value)) == [], value
        assert ":violet[\\[1\\]]" in value  # the code-owned citation marker style is kept
    # the genuine, code-owned badge still renders for the citation itself
    assert any(m.value.startswith(":green-badge[:material/verified: Verified]") for m in at.markdown)


@pytest.mark.parametrize("payload", list(BOUNDARY_PAYLOADS.values()), ids=list(BOUNDARY_PAYLOADS))
def test_model_text_cannot_draw_badges_through_code_or_fence_boundaries(no_network, payload):
    """UI-04: the answer body Streamlit receives is inert for every demonstrated boundary bypass, for completed
    and non-completed runs, while the genuine code-owned Verified badge of the citation still renders."""
    for status in (RunStatus.COMPLETED, RunStatus.ABSTAINED):
        at = ask(envelope(status, md="probe-claim " + payload + " [1]"), lineage=Registry({ACC: ["0001751788"]}))
        body = [m.value for m in at.markdown if "probe-claim" in m.value]
        assert len(body) == 1, "answer body not rendered"
        assert canonical_violations(body[0]) == [], body[0]
        assert any(m.value.startswith(":green-badge[:material/verified: Verified]") for m in at.markdown)


# ------------------------------------------------------------------------------- UI-DEF-01 / UI-04 SEC links
def _link_urls(at: AppTest) -> list[str]:
    return [el.proto.url for el in at.get("link_button")]


def _lineage_row(accession: str, archive_cik: str | None):
    """A filing-registry row (P-UI-04) for ``accession`` built from a demo row. ``model_copy`` does not validate,
    so a malformed archive CIK can be injected to check that it is never trusted."""
    from cii.contracts.app_views import FilingSearch

    row = build_services().lineage.list_filings(FilingSearch(page_size=1)).items[0]
    return row.model_copy(
        update={"filing": row.filing.model_copy(update={"accession_number": accession, "archive_cik": archive_cik})}
    )


class Registry:
    """Filing registry whose rows report the given archive CIK per accession (several rows = several filers)."""

    def __init__(self, rows: dict[str, list[str | None]], *, fail: bool = False) -> None:
        self._rows, self._fail, self.calls = rows, fail, 0

    def list_filings(self, q):
        from cii.contracts.app_views import Page

        self.calls += 1
        if self._fail:
            raise RuntimeError("registry unavailable 0001751788-26-000147")
        rows = [(acc, cik) for acc, ciks in self._rows.items() for cik in ciks if q.accession in (None, acc)]
        items = [_lineage_row(acc, cik) for acc, cik in rows]
        return Page(items=items, total=len(items), page=1, page_size=q.page_size)


def test_co_registrant_citation_keeps_sec_links_in_demo_mode(no_network):
    at = ask(envelope(), lineage=Registry({ACC: ["0001751788"]}))
    text = texts(at)
    assert "SEC link failed validation" not in text
    assert [b.label for b in at.button if b.label in ("Open on SEC.gov", "Filing index")] == [
        "Open on SEC.gov",
        "Filing index",
    ]


def test_co_registrant_citation_opens_archive_cik_urls_in_live_mode(no_network):
    at = ask(envelope(), mode=ServiceMode.LIVE, lineage=Registry({ACC: ["0001751788"]}))
    assert "SEC link failed validation" not in texts(at)
    assert _link_urls(at) == [DOC_URL, INDEX_URL]


@pytest.mark.parametrize(
    ("doc_url", "index_url"),
    [
        # (another host or scheme is already rejected by the Citation contract's ArchiveUrl type)
        (DOC_URL.replace("dow-20260930.htm", "../../x.htm"), INDEX_URL),  # path traversal
        (DOC_URL.replace("000175178826000147", "000175178826000148"), INDEX_URL),  # other accession
        (DOC_URL + "?download=1", INDEX_URL),  # query string
        (DOC_URL, INDEX_URL.replace("/1751788/", "/29915/")),  # links from two different archive folders
    ],
    ids=["traversal", "accession", "query", "mixed-folders"],
)
def test_structurally_invalid_sec_links_are_still_suppressed(no_network, doc_url, index_url):
    at = ask(
        envelope(citations=[citation(doc_url=doc_url, index_url=index_url)]),
        mode=ServiceMode.LIVE,
        lineage=Registry({ACC: ["0001751788"]}),
    )
    assert "SEC link failed validation and is not shown." in texts(at)
    assert _link_urls(at) == []


def _filing_line_app() -> None:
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
        archive_cik="0001751788",  # the archive filer; the calculation's facts belong to the co-registrant
        sec_primary_document_url=base + "dow-20260930.htm",
        sec_filing_index_url=base + acc + "-index.htm",
    )
    _filing_line(ref, demo=False, key="basis")
    _filing_line(ref.model_copy(update={"archive_cik": "0000029915"}), demo=False, key="wrong")


def test_calculation_basis_filing_validates_against_its_archive_cik(no_network):
    at = AppTest.from_function(_filing_line_app)
    at.run()
    assert not at.exception, at.exception
    assert len(_link_urls(at)) == 2  # the correct archive CIK: both links
    assert sum("SEC link failed validation" in c.value for c in at.caption) == 1  # a contradicting archive CIK


# ------------------------------------------------------------------------------- UI-DEF-03 non-completed runs
STALE_TEXT = "Availability was last confirmed more than 48 hours ago"
REFUSAL = RefusalInfo(
    decision=PolicyDecision.REFUSE_INVESTMENT_ADVICE,
    template_key="investment_advice",
    message="I cannot recommend buying or selling securities.",
    suggestion="Try a factual question instead.",
)
CLARIFY = RefusalInfo(
    decision=PolicyDecision.CLARIFY,
    template_key="clarify",
    message="Which company do you mean?",
    suggestion=None,
)


@pytest.mark.parametrize(
    "status", [RunStatus.ABSTAINED, RunStatus.TIMED_OUT, RunStatus.BUDGET_EXHAUSTED, RunStatus.FAILED]
)
def test_non_completed_runs_keep_warnings_freshness_and_partial_evidence(no_network, status):
    at = ask(envelope(status, md="The run stopped early."))
    text = texts(at)
    assert "The run stopped early." in text
    assert STALE_TEXT in text  # J §10: the stale-availability warning is attached to every answer
    assert "Data freshness" in text and "Co-registrant Sub Inc." in text
    assert "Sources · 1" in text  # whatever evidence the service returned (ADR-0011 overrun rule)
    assert "ended before a complete answer was written" in text  # partial evidence is labelled as such
    assert "Filings cited in the latest answer" in text  # the inspector follows the latest answer


@pytest.mark.parametrize(("status", "info"), [(RunStatus.REFUSED, REFUSAL), (RunStatus.NEEDS_CLARIFICATION, CLARIFY)])
def test_refusals_and_clarifications_keep_explanation_warnings_and_freshness(no_network, status, info):
    at = ask(envelope(status, md=None, citations=[], refusal=info))
    text = texts(at)
    assert info.message in text
    if info.suggestion:
        assert info.suggestion in text
    assert STALE_TEXT in text and "Data freshness" in text
    assert "Sources · " not in text and "ended before a complete answer" not in text


def test_completed_answer_rendering_is_unchanged(no_network):
    at = ask(envelope())
    text = texts(at)
    assert "Finding" in text and "Sources · 1" in text and STALE_TEXT in text and "Data freshness" in text
    assert "ended before a complete answer" not in text
