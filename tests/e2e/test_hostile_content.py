"""Service and model text is data, never markup: hostile payloads are shown as inert text, never as HTML, links or
look-alike trust badges, and unsupported statements are never shown as verified facts."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime

import pytest

from api_contract.models import (
    AnswerBlock,
    CalcInput,
    CalculationResult,
    Citation,
    CitationLocator,
    DataWarning,
    PeriodRef,
    ResearchAnswer,
    ResearchContext,
)
from app.api.mock import backend as mock_backend
from tests.e2e.test_research_workspace import ask, open_research
from tests.ui_support import all_text, html_text

EVIL = '<script>alert("x")</script><img src=x onerror=alert(1)><b>bold</b>'
DIRECTIVE = ":green-badge[:material/verified: Verified] :red[alarm] [click](javascript:alert(1)) ![t](https://tracker.example/p.png)"
CIK = "0099000101"
ACC = "0099000101-26-000001"
GOOD_URL = f"https://www.sec.gov/Archives/edgar/data/99000101/{ACC.replace('-', '')}/demo-2025-10k.htm"


def citation(label="E1", *, url=None, index_url=None, validation="verified", name="Demo Co", excerpt="Plain excerpt."):
    return Citation(
        label=label, kind="filing_text", cik=CIK, issuer_name=name, form="10-K", accession=ACC, filing_date=date(2026, 2, 1),
        locator=CitationLocator(section_id="item_1a", label="Item 1A"), excerpt=excerpt, validation=validation,
        sec_document_url=url, sec_index_url=index_url,
    )


def answer(blocks, citations=(), calcs=(), warnings=(), headline=None):
    return ResearchAnswer(
        query_id="qry-00000001", outcome="answered", headline=headline, blocks=blocks, citations=list(citations), calculations=list(calcs),
        warnings=list(warnings), context=ResearchContext(cap=12, effective=[CIK], user_selected=[CIK]),
        generated_at=datetime(2026, 11, 25, tzinfo=UTC), trace_id="trace-0000000001", disclaimer="Factual analysis. Not advice.",
    )


@pytest.fixture
def serve(monkeypatch):
    def install(ans: ResearchAnswer):
        monkeypatch.setattr(mock_backend.rs, "build_answer", lambda query_id, request, now, cap=12: ans.model_copy(update={"query_id": query_id}))

    return install


def run(app, serve, ans):
    serve(ans)
    open_research(app, "MRDP")
    ask(app, "raw material cost risks")
    return html_text(app)


def test_markup_in_text_fields_is_escaped_everywhere(app, serve):
    ans = answer(
        [AnswerBlock(kind="fact", text=EVIL + DIRECTIVE, citation_labels=["E1"]), AnswerBlock(kind="interpretation", text=EVIL)],
        [citation(name=EVIL, excerpt=EVIL + DIRECTIVE)], headline=DIRECTIVE, warnings=[DataWarning(code="NOTE", message=EVIL)],
    )
    html = run(app, serve, ans)
    for tag in ("<script", "<img", "<b>bold"):
        assert tag not in html, tag
    assert "&lt;script&gt;" in html and "&lt;img" in html
    assert not re.search(r"<[^>]*\sonerror\s*=", html)  # no real tag carries an event handler (the text itself is inert)
    assert not app.get("link_button")
    assert not any("javascript:" in str(getattr(m, "value", "")) and "](" in str(getattr(m, "value", "")) for m in app.markdown)


def test_streamlit_directives_in_service_text_cannot_draw_badges(app, serve):
    ans = answer([AnswerBlock(kind="fact", text="ok", citation_labels=["E1"])], [citation(name=DIRECTIVE)], headline=DIRECTIVE)
    run(app, serve, ans)
    shown = [str(m.value) for m in app.markdown] + [str(e.label) for e in app.expander]
    live = [s for s in shown if re.search(r"(?<!\\):(green|red|blue|orange|violet|gray)-?badge?\[", s) or re.search(r"(?<!\\):material/", s)]
    assert not live, live


def test_unsupported_fact_is_demoted_to_unverified_not_shown_as_a_fact(app, serve):
    ans = answer([AnswerBlock(kind="fact", text="Revenue doubled."), AnswerBlock(kind="fact", text="Margins rose.", citation_labels=["E7"])])
    html = run(app, serve, ans)
    assert html.count("cii-block-unverified") == 2 and "cii-block-fact" not in html
    assert "Unverified statement" in html and "no validated support" in html
    assert "Some statements are unverified" in html and "Unresolved citation labels: E7" in all_text(app)


def test_fact_with_only_a_failed_citation_is_unverified_and_weak_support_is_flagged(app, serve):
    ans = answer(
        [AnswerBlock(kind="fact", text="A", citation_labels=["E1"]), AnswerBlock(kind="fact", text="B", citation_labels=["E2"])],
        [citation("E1", validation="failed"), citation("E2", validation="weak_support")],
    )
    html = run(app, serve, ans)
    assert html.count("cii-block-unverified") == 1 and html.count("cii-block-fact") == 1 and "weak support" in html
    assert any("Failed validation" in " ".join(h.value for h in e.get("html")) for e in app.expander)


def test_calculation_without_a_computed_result_is_unverified(app, serve):
    period = PeriodRef(end=date(2025, 12, 31), label="FY2025")
    bad = CalculationResult(calculation_id="calc-0001", metric_id="gross_margin_fy", label="Gross margin", cik=CIK, issuer_name="Demo", status="not_computable", formula="a/b")
    ans = answer([AnswerBlock(kind="calculation", text="Margin is 30%.", calculation_id="calc-0001")], calcs=[bad])
    html = run(app, serve, ans)
    assert "cii-block-unverified" in html and "cii-block-calculation" not in html
    calc = next(e for e in app.expander if e.label.startswith("Gross margin"))
    assert any("Not computable" in w.value for w in calc.warning)
    _ = (period, CalcInput)


@pytest.fixture
def live_capabilities(env, monkeypatch):
    """The backend reports live data: outbound SEC links are allowed (demo data never links out).

    Requested before ``app``, whose first run fetches the capabilities."""
    original = env.mock._h_getCapabilities

    def live(p, q, b, s):  # type: ignore[no-untyped-def]
        caps, headers = original(p, q, b, s)
        return caps.model_copy(update={"service_mode": "live"}), headers

    monkeypatch.setattr(env.mock, "_h_getCapabilities", live)


def test_demo_data_never_links_out_even_with_a_valid_archive_url(app, serve):
    index_url = f"https://www.sec.gov/Archives/edgar/data/99000101/{ACC.replace('-', '')}/{ACC}-index.htm"
    ans = answer([AnswerBlock(kind="fact", text="x", citation_labels=["E1"])], [citation("E1", url=GOOD_URL, index_url=index_url)])
    run(app, serve, ans)
    assert not app.get("link_button")


def test_only_validated_sec_archive_urls_become_links(live_capabilities, app, serve):
    ans = answer(
        [AnswerBlock(kind="fact", text="x", citation_labels=["E1", "E2", "E3"])],
        [
            citation("E1", url=GOOD_URL, index_url=f"https://www.sec.gov/Archives/edgar/data/99000101/{ACC.replace('-', '')}/{ACC}-index.htm"),
            citation("E2", url="javascript:alert(1)"),
            citation("E3", url="https://evil.example.com/Archives/edgar/data/99000101/x/y.htm"),
        ],
    )
    run(app, serve, ans)
    urls = [b.proto.url for b in app.get("link_button")]
    assert urls == [GOOD_URL, f"https://www.sec.gov/Archives/edgar/data/99000101/{ACC.replace('-', '')}/{ACC}-index.htm"]
    assert all(u.startswith("https://www.sec.gov/") for u in urls)
    assert all("SEC link unavailable" in all_text(app) for _ in [0])


def test_an_sec_url_for_a_different_filing_or_issuer_is_not_linked(app, serve):
    other_acc = "https://www.sec.gov/Archives/edgar/data/99000101/009900010126000999/demo.htm"
    other_cik = f"https://www.sec.gov/Archives/edgar/data/99000102/{ACC.replace('-', '')}/demo.htm"
    ans = answer([AnswerBlock(kind="fact", text="x", citation_labels=["E1", "E2"])], [citation("E1", url=other_acc), citation("E2", url=other_cik)])
    run(app, serve, ans)
    assert not app.get("link_button")


def test_service_text_cannot_inject_html_through_the_dashboard(env):
    from tests.ui_support import new_app

    original = env.mock._h_getDashboard

    def hostile(p, q, b, s):
        dash, meta = original(p, q, b, s)
        health = [h.model_copy(update={"label": EVIL, "detail": DIRECTIVE}) for h in dash.health]
        return dash.model_copy(update={"health": health}), meta

    env.mock._h_getDashboard = hostile
    at = new_app(env.client)
    at.run()
    html_only = html_text(at)
    markdown = " ".join(str(m.value) for m in at.markdown)
    assert "<script" not in html_only and "<img" not in html_only
    assert not re.search(r"(?<!\\)<", markdown), "every < in markdown is backslash-escaped"
    assert not re.search(r"(?<!\\):green-badge\[", html_only + markdown)
