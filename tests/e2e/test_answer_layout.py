"""The reworked answer layout (remediation 2026-12-02): a summary, one availability notice, key metrics with
explicit units and periods, evidence by company, calculation details once, missing evidence stated.

Answers are served through the mock backend (the real contract), shaped like production run 103a7999
("Compare Dow and LyondellBasell on revenue, net income, operating margin and debt").
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

import pytest

from api_contract.models import AnswerBlock, DataWarning
from app.api.mock import backend as mock_backend
from tests.e2e.test_research_workspace import ask, open_research
from tests.ui_answers import (
    DOW_CIK,
    FY2024,
    GROUPED_NOTICE,
    LYB_CIK,
    NCI,
    REVENUE,
    calc,
    comparison_answer,
    comparison_calculations,
    comparison_citations,
    text_citation,
)
from tests.ui_support import html_text


@pytest.fixture
def serve(monkeypatch):
    def install(ans):  # type: ignore[no-untyped-def]
        monkeypatch.setattr(mock_backend.rs, "build_answer", lambda query_id, request, now, cap=12: ans.model_copy(update={"query_id": query_id}))

    return install


def show(app, serve, ans) -> str:  # type: ignore[no-untyped-def]
    serve(ans)
    open_research(app, "MRDP")
    ask(app, "Compare Dow and LyondellBasell on revenue, net income, operating margin and debt")
    return html_text(app)


def metrics_html(html: str) -> str:
    match = re.search(r'<table class="cii-table cii-metrics">.*?</table>', html, flags=re.DOTALL)
    assert match, "no key-metrics table"
    return match.group(0)


def rows(table: str) -> dict[str, list[str]]:
    """Row label -> its cells' text (unit first), tags stripped."""
    out: dict[str, list[str]] = {}
    for row in re.findall(r"<tr><th scope=\"row\">(.*?)</tr>", table, flags=re.DOTALL):
        label = re.sub(r"<span class=\"cii-basis.*", "", row.split("</th>")[0])
        cells = [re.sub(r"<span class=\"cii-(cite|sr)\"[^>]*>.*?</span>|<[^>]+>", "", c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, flags=re.DOTALL)]
        out[label] = cells
    return out


# --- multi-company comparison --------------------------------------------------------------------------------


def test_a_two_company_comparison_has_one_metrics_table_with_units_periods_and_negatives(app, serve):
    html = show(app, serve, comparison_answer())
    table = metrics_html(html)
    # one column per issuer and period, named in the header
    assert re.findall(r'<th scope="col" class="num">(.*?)<span class="cii-col-period">(.*?)</span>', table) == [
        ("DOW INC.", "FY2025"), ("LyondellBasell Industries N.V.", "FY2025"),
    ]
    got = rows(table)
    assert got[REVENUE] == ["USD millions", "39,968.0", "30,153.0"]
    assert got[NCI] == ["USD millions", "−2,444.0▲", "−738.0▲"]  # true minus sign; ▲ = data warning
    assert got["Operating margin, fiscal year (operating-income based)"] == ["%", "Not available", "−1.4"]
    assert got["Pre-tax margin (income before income taxes / revenue), fiscal year"] == ["%", "−6.3", "−2.4"]
    # each row says whether the value is as filed or computed
    assert table.count('cii-basis-reported">Reported') == 2 and table.count('cii-basis-calculated">Calculated') == 2
    assert "Negative values carry a minus sign" in table and "carries a data warning" in table
    # the cells carry their evidence labels
    assert '<span class="cii-cite" title="Evidence E1">E1</span>' in table


def test_each_calculation_is_shown_once_with_its_formula_and_inputs(app, serve):
    html = show(app, serve, comparison_answer())
    titles = [e.label for e in app.expander if " · Reported" in e.label or " · Calculated" in e.label]
    assert len(titles) == len(set(titles)) == 8
    ptm = next(e for e in app.expander if e.label.startswith("Pre-tax margin") and "DOW" in e.label)
    body = " ".join(str(h.value) for h in ptm.get("html"))
    assert "pretax_income / revenue" in body and "Calculated by the CII engine from filed values" in body
    assert "−2,511,000,000" in body and "−6.2825%" in body  # exact filed input; value before rounding
    # the summary does not repeat a per-calculation value line under each statement
    assert "cii-num" not in html and html.count("Revenue (reported), fiscal year") == 1
    # on a phone each input row is a card: its labels ("XBRL concept") stay whole beside a long concept name
    from tests.helpers import REPO_ROOT

    css = (REPO_ROOT / "app" / "theme" / "components.css").read_text(encoding="utf-8")
    assert 'class="cii-table cii-stack cii-inputs"' in body
    assert re.search(r"\.cii-inputs td::before \{[^}]*white-space: nowrap", css)


def test_a_calculation_without_a_value_says_so_once_and_points_to_its_reason(app, serve):
    missing = DataWarning(code="FACTS_MISSING", cik=DOW_CIK, message="Reported XBRL values needed for this metric are not available for the requested period.")
    calcs = [c.model_copy(update={"warnings": [missing]}) if c.calculation_id == "calc-dow-opm" else c for c in comparison_calculations()]
    show(app, serve, comparison_answer(calculations=calcs))
    opm = next(e for e in app.expander if e.label.startswith("Operating margin") and "DOW" in e.label)
    body = " ".join(str(h.value) for h in opm.get("html"))
    assert "Not computable. No value is shown; the reason is listed below." in body
    assert "(not computable)" not in body and missing.message in body


def test_the_summary_comes_first_and_missing_evidence_is_stated_after_the_metrics(app, serve):
    html = show(app, serve, comparison_answer())
    order = [html.index(marker) for marker in (">Summary<", "Availability check overdue.", ">Key metrics<", ">Missing evidence and caveats<")]
    assert order == sorted(order)
    caveats = html[html.index(">Missing evidence and caveats<"):]
    assert "cii-block-missing_evidence" in caveats and "reports no operating income (us-gaap:OperatingIncomeLoss)" in caveats
    assert "including noncontrolling interests (us-gaap:ProfitLoss)" in caveats


def test_sources_are_grouped_by_company_and_filing(app, serve):
    html = show(app, serve, comparison_answer())
    assert re.findall(r'class="cii-company-name">(.*?)<', html) == ["DOW INC.", "LyondellBasell Industries N.V."]
    assert 'class="cii-filing">10-K · fiscal year ended 2025-12-31 · filed 2026-02-03<' in html
    assert 'class="cii-filing">10-K · fiscal year ended 2025-12-31 · filed 2026-02-20<' in html
    # (labels are Markdown-escaped: backslashes, and an invisible word joiner after each colon)
    sources = [e.label.replace("\\", "").replace("\u2060", "") for e in app.expander if e.label.replace("\\", "").startswith("[E")]
    assert sources[:3] == ["[E1] 10-K · XBRL facts · us-gaap:Revenues", "[E3] 10-K · XBRL facts · us-gaap:ProfitLoss",
                           "[E6] 10-K · XBRL facts · us-gaap:IncomeLossFromContinuingOperationsBeforeIncomeTaxes"]
    assert len(sources) == 7


# --- one availability notice -----------------------------------------------------------------------------------


def test_a_grouped_availability_warning_is_one_notice_with_each_issuers_time(app, serve):
    html = show(app, serve, comparison_answer())
    assert html.count("Availability check overdue.") == 1 and html.count("more than 48 hours ago") == 1
    assert "Dow Inc. (00:12 UTC) and LyondellBasell Industries N.V. (00:07 UTC)" in html
    assert "Applies to:" not in html  # the issuers are named in the notice itself


def test_per_issuer_availability_warnings_from_an_older_service_are_one_notice(app, serve):
    legacy = [
        DataWarning(code="STALE_AVAILABILITY", cik=DOW_CIK, message="SEC filing availability was last checked on 2026-11-30 00:12 UTC, more than 48 hours ago."),
        DataWarning(code="STALE_AVAILABILITY", cik=LYB_CIK, message="SEC filing availability was last checked on 2026-11-30 00:07 UTC, more than 48 hours ago."),
    ]
    html = show(app, serve, comparison_answer(warnings=legacy))
    assert html.count("Availability check overdue.") == 1
    assert "for DOW INC. (2026-11-30 00:12 UTC) and LyondellBasell Industries N.V. (2026-11-30 00:07 UTC)" in html


def test_no_notice_when_no_availability_check_is_overdue(app, serve):
    html = show(app, serve, comparison_answer(warnings=[], stale=False))
    assert "Availability check overdue" not in html and "48 hours" not in html


def test_other_warnings_stay_separate_from_the_availability_notice(app, serve):
    warnings = [
        DataWarning(code="STALE_AVAILABILITY", message=GROUPED_NOTICE),
        DataWarning(code="FACTS_MISSING", cik=DOW_CIK, message="Total debt is not reported for this period."),
        DataWarning(code="NON_ALIGNED_FISCAL_PERIODS", message="Fiscal years end on different dates; comparison is approximate."),
    ]
    html = show(app, serve, comparison_answer(warnings=warnings))
    assert html.count("Availability check overdue.") == 1
    caveats = html[html.index(">Missing evidence and caveats<"):]
    assert "Facts Missing.</b> Total debt is not reported for this period." in caveats and "Applies to: DOW INC.</span>" in caveats
    assert "DOW INC.." not in caveats  # the issuer name's own full stop ends the sentence
    assert "Non Aligned Fiscal Periods." in caveats


# --- content shapes ----------------------------------------------------------------------------------------------


def test_a_long_excerpt_is_shown_whole_and_wraps(app, serve):
    long_word = "polyethylene-" * 40
    excerpt = ("Feedstock costs may rise faster than selling prices. " * 20 + long_word)[:1500]
    ans = comparison_answer(
        blocks=[AnswerBlock(kind="fact", text="Dow says feedstock costs can rise faster than prices.", citation_labels=["E1"], cik=DOW_CIK)],
        citations=[text_citation("E1", DOW_CIK, excerpt)], calculations=[], warnings=[],
    )
    show(app, serve, ans)
    source = next(e for e in app.expander if e.label.replace("\\", "").startswith("[E1]"))
    body = " ".join(str(h.value) for h in source.get("html"))
    assert f'<blockquote class="cii-excerpt">{excerpt}</blockquote>' in body
    from tests.helpers import REPO_ROOT

    css = (REPO_ROOT / "app" / "theme" / "components.css").read_text(encoding="utf-8")
    assert re.search(r"\.cii-excerpt \{[^}]*overflow-wrap: anywhere", css)


def test_a_markdown_table_in_a_statement_is_drawn_as_a_table(app, serve):
    text = "Revenue by company:\n| Company | Revenue |\n|---|---:|\n| Dow | 39,968 |\n| LyondellBasell | 30,153 |"
    ans = comparison_answer(blocks=[AnswerBlock(kind="interpretation", text=text)], calculations=[], citations=[], warnings=[])
    html = show(app, serve, ans)
    assert "|---" not in html and "| Dow |" not in html
    assert '<th scope="col">Company</th><th scope="col">Revenue</th>' in html and '<td data-label="Revenue">39,968</td>' in html


def test_a_repeated_statement_is_shown_and_counted_once(app, serve):
    same = AnswerBlock(kind="calculation", text="LyondellBasell's operating margin was -1.4%.", citation_labels=["E5"], calculation_id="calc-lyb-opm")
    ans = comparison_answer(blocks=[same, same.model_copy()], warnings=[])
    html = show(app, serve, ans)
    assert html.count("LyondellBasell&#x27;s operating margin was -1.4%.") == 1
    assert "Evidence classes in this answer: 1 calculated" in " ".join(str(c.value) for c in app.caption)


def test_two_periods_of_one_metric_are_separate_columns(app, serve):
    calcs = [
        *comparison_calculations()[:2],
        calc("calc-dow-rev-24", "revenue_fy", REVENUE, DOW_CIK, "42964000000", "usd", "revenue", [("Revenue", "us-gaap:Revenues", "42964000000")], labels=["E1"], period=FY2024),
    ]
    html = show(app, serve, comparison_answer(calculations=calcs, citations=comparison_citations()[:2], blocks=[], warnings=[]))
    table = metrics_html(html)
    assert re.findall(r'<th scope="col" class="num">(.*?)<span class="cii-col-period">(.*?)</span>', table) == [
        ("DOW INC.", "FY2025"), ("LyondellBasell Industries N.V.", "FY2025"), ("DOW INC.", "FY2024"),
    ]
    assert rows(table)[REVENUE] == ["USD millions", "39,968.0", "30,153.0", "42,964.0"]


def test_net_income_definitions_never_share_a_row(app, serve):
    parent = calc("calc-lyb-ni-parent", "net_income_fy", "Net income (reported), fiscal year", LYB_CIK, "-739000000", "usd", "net_income",
                  [("Net income", "us-gaap:NetIncomeLoss", "-739000000")], labels=["E4"])
    calcs = [comparison_calculations()[2], parent]
    html = show(app, serve, comparison_answer(calculations=calcs, blocks=[], warnings=[]))
    got = rows(metrics_html(html))
    assert got[NCI] == ["USD millions", "−2,444.0▲", "—"]
    assert got["Net income (reported), fiscal year"] == ["USD millions", "—", "−739.0"]


def test_a_single_company_answer_has_one_value_column(app, serve):
    calcs = [c for c in comparison_calculations() if c.cik == LYB_CIK]
    html = show(app, serve, comparison_answer(calculations=calcs, blocks=[], warnings=[], ciks=(LYB_CIK,)))
    table = metrics_html(html)
    assert table.count('<th scope="col" class="num">') == 1 and "LyondellBasell Industries N.V." in table


def test_markup_in_metric_labels_and_values_is_inert(app, serve):
    evil = '<img src=x onerror=alert(1)>'
    bad = calc("calc-evil", "revenue_fy", evil, DOW_CIK, "1000000", "usd", "revenue", [(evil, "us-gaap:Revenues", "1000000")], labels=["E1"])
    html = show(app, serve, comparison_answer(calculations=[bad], blocks=[], warnings=[]))
    assert "<img" not in html and "&lt;img src=x onerror=alert(1)&gt;" in html


def test_the_stored_time_of_the_answer_is_shown_in_utc(app, serve):
    show(app, serve, comparison_answer().model_copy(update={"generated_at": datetime(2026, 12, 2, 23, 42, tzinfo=UTC)}))
    assert any("2026-12-02 23" in str(c.value) for c in app.caption)
