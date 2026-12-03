"""Research answers for rendering tests, shaped like the production Dow / LyondellBasell comparison.

The figures are the FY2025 values in the independent SEC truth table (tests/fixtures/sec/truth/), as the
public API sends them: USD amounts in whole dollars, margins in percentage points. Dow reports no
us-gaap:OperatingIncomeLoss, so its operating margin is not computable and the pre-tax margin is shown instead.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from api_contract.models import (
    AnswerBlock,
    CalcInput,
    CalculationResult,
    Citation,
    CitationLocator,
    DataWarning,
    IssuerFreshness,
    PeriodRef,
    ResearchAnswer,
    ResearchContext,
)

DOW_CIK, LYB_CIK = "0001751788", "0001489393"
DOW_NAME, LYB_NAME = "DOW INC.", "LyondellBasell Industries N.V."
DOW_ACC, LYB_ACC = "0001751788-26-000018", "0001489393-26-000010"
FY2025 = PeriodRef(start=date(2025, 1, 1), end=date(2025, 12, 31), fiscal_year=2025, fiscal_period="FY", label="FY2025")
FY2024 = PeriodRef(start=date(2024, 1, 1), end=date(2024, 12, 31), fiscal_year=2024, fiscal_period="FY", label="FY2024")
GROUPED_NOTICE = (
    "SEC filing availability was last checked on 2026-11-30, for Dow Inc. (00:12 UTC) and LyondellBasell "
    "Industries N.V. (00:07 UTC), more than 48 hours ago, so a filing made since then would not be included yet. "
    "The figures and passages shown come from the filings already loaded."
)


def _who(cik: str) -> tuple[str, str]:
    return (DOW_NAME, DOW_ACC) if cik == DOW_CIK else (LYB_NAME, LYB_ACC)


def xbrl_citation(label: str, cik: str, concept: str) -> Citation:
    name, acc = _who(cik)
    return Citation(
        label=label, kind="calculation_input", cik=cik, issuer_name=name, form="10-K", accession=acc,
        filing_date=date(2026, 2, 3) if cik == DOW_CIK else date(2026, 2, 20), period_end=date(2025, 12, 31),
        locator=CitationLocator(label=f"XBRL facts · {concept}"), excerpt=None, validation="verified",
    )


def text_citation(label: str, cik: str, excerpt: str, *, section: str = "Item 1A — Risk Factors") -> Citation:
    name, acc = _who(cik)
    return Citation(
        label=label, kind="filing_text", cik=cik, issuer_name=name, form="10-K", accession=acc,
        filing_date=date(2026, 2, 3) if cik == DOW_CIK else date(2026, 2, 20), period_end=date(2025, 12, 31),
        locator=CitationLocator(section_id="item_1a", label=section, page_hint=21), excerpt=excerpt, validation="verified",
    )


def calc(
    calc_id: str, metric_id: str, label: str, cik: str, value: str | None, unit: str | None, formula: str,
    inputs: list[tuple[str, str, str]], *, labels: list[str], status: str = "ok", period: PeriodRef = FY2025,
    warnings: list[DataWarning] | None = None,
) -> CalculationResult:
    name, acc = _who(cik)
    return CalculationResult(
        calculation_id=calc_id, metric_id=metric_id, label=label, cik=cik, issuer_name=name, status=status,  # type: ignore[arg-type]
        value=value, unit=unit, currency="USD" if unit == "usd" else None, period=period, formula=formula,  # type: ignore[arg-type]
        inputs=[CalcInput(label=i_label, concept=concept, value=v, unit="USD", period=period, accession=acc, cik=cik) for i_label, concept, v in inputs],
        citation_labels=labels, warnings=warnings or [],
    )


REVENUE = "Revenue (reported), fiscal year"
NCI = "Net income including noncontrolling interests (reported), fiscal year"
OPM = "Operating margin, fiscal year (operating-income based)"
PTM = "Pre-tax margin (income before income taxes / revenue), fiscal year"
NCI_WARNING = DataWarning(code="NET_INCOME_INCLUDES_NCI", message="Consolidated net income including noncontrolling interests (us-gaap:ProfitLoss).", severity="info")


def comparison_calculations() -> list[CalculationResult]:
    return [
        calc("calc-dow-rev", "revenue_fy", REVENUE, DOW_CIK, "39968000000", "usd", "revenue", [("Revenue", "us-gaap:Revenues", "39968000000")], labels=["E1"]),
        calc("calc-lyb-rev", "revenue_fy", REVENUE, LYB_CIK, "30153000000", "usd", "revenue", [("Revenue", "us-gaap:Revenues", "30153000000")], labels=["E2"]),
        calc("calc-dow-ni", "net_income_fy", NCI, DOW_CIK, "-2444000000", "usd", "net_income", [("Net income", "us-gaap:ProfitLoss", "-2444000000")],
             labels=["E3"], status="ok_with_warnings", warnings=[NCI_WARNING]),
        calc("calc-lyb-ni", "net_income_fy", NCI, LYB_CIK, "-738000000", "usd", "net_income", [("Net income", "us-gaap:ProfitLoss", "-738000000")],
             labels=["E4"], status="ok_with_warnings", warnings=[NCI_WARNING]),
        calc("calc-dow-opm", "operating_margin_fy", OPM, DOW_CIK, None, None, "operating_income / revenue", [], labels=[], status="not_computable"),
        calc("calc-lyb-opm", "operating_margin_fy", OPM, LYB_CIK, "-1.392896", "percent", "operating_income / revenue",
             [("Operating income", "us-gaap:OperatingIncomeLoss", "-420000000"), ("Revenue", "us-gaap:Revenues", "30153000000")], labels=["E5"]),
        calc("calc-dow-ptm", "pretax_margin_fy", PTM, DOW_CIK, "-6.282526", "percent", "pretax_income / revenue",
             [("Income before income taxes", "us-gaap:IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest", "-2511000000"),
              ("Revenue", "us-gaap:Revenues", "39968000000")], labels=["E6"]),
        calc("calc-lyb-ptm", "pretax_margin_fy", PTM, LYB_CIK, "-2.371240", "percent", "pretax_income / revenue",
             [("Income before income taxes", "us-gaap:IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest", "-715000000"),
              ("Revenue", "us-gaap:Revenues", "30153000000")], labels=["E7"]),
    ]


def comparison_citations() -> list[Citation]:
    return [
        xbrl_citation("E1", DOW_CIK, "us-gaap:Revenues"), xbrl_citation("E2", LYB_CIK, "us-gaap:Revenues"),
        xbrl_citation("E3", DOW_CIK, "us-gaap:ProfitLoss"), xbrl_citation("E4", LYB_CIK, "us-gaap:ProfitLoss"),
        xbrl_citation("E5", LYB_CIK, "us-gaap:OperatingIncomeLoss"),
        xbrl_citation("E6", DOW_CIK, "us-gaap:IncomeLossFromContinuingOperationsBeforeIncomeTaxes"),
        xbrl_citation("E7", LYB_CIK, "us-gaap:IncomeLossFromContinuingOperationsBeforeIncomeTaxes"),
    ]


def comparison_blocks() -> list[AnswerBlock]:
    return [
        AnswerBlock(kind="calculation", text="Dow had revenue of USD 39,968.0 million in FY2025, while LyondellBasell had USD 30,153.0 million.",
                    citation_labels=["E1", "E2"], calculation_ids=["calc-dow-rev", "calc-lyb-rev"]),
        AnswerBlock(kind="calculation", text="Dow reported net income of USD -2,444.0 million and LyondellBasell USD -738.0 million.",
                    citation_labels=["E3", "E4"], calculation_ids=["calc-dow-ni", "calc-lyb-ni"]),
        AnswerBlock(kind="calculation", text="LyondellBasell's operating margin was -1.4%.", citation_labels=["E5"], calculation_id="calc-lyb-opm", cik=LYB_CIK),
        AnswerBlock(kind="calculation", text="Dow's pre-tax margin was -6.3%, and LyondellBasell's pre-tax margin was -2.4%.",
                    citation_labels=["E6", "E7"], calculation_ids=["calc-dow-ptm", "calc-lyb-ptm"]),
        AnswerBlock(kind="interpretation", text="Both companies reported losses in FY2025; Dow's pre-tax loss was larger relative to its revenue."),
        AnswerBlock(kind="missing_evidence", cik=DOW_CIK, text=(
            "Operating margin, fiscal year (operating-income based), DOW INC., FY2025: not available: the issuer reports no "
            "operating income (us-gaap:OperatingIncomeLoss) for this period, so it is not calculated. Shown instead for "
            "reference: Pre-tax margin, a different measure that also includes interest and other non-operating items")),
        AnswerBlock(kind="missing_evidence", text=(
            "Net income for DOW INC. and LyondellBasell Industries N.V. is consolidated net income including noncontrolling "
            "interests (us-gaap:ProfitLoss), as labelled on each calculation; no parent-only net income (us-gaap:NetIncomeLoss) was used.")),
    ]


def freshness(checked: dict[str, datetime | None] | None = None, *, stale: bool = True) -> list[IssuerFreshness]:
    checked = checked if checked is not None else {DOW_CIK: datetime(2026, 11, 30, 0, 12, tzinfo=UTC), LYB_CIK: datetime(2026, 11, 30, 0, 7, tzinfo=UTC)}
    return [
        IssuerFreshness(cik=cik, issuer_name=_who(cik)[0], availability_checked_at=at, latest_filing_date=date(2026, 10, 23), stale=stale)
        for cik, at in checked.items()
    ]


def comparison_answer(
    *, warnings: list[DataWarning] | None = None, blocks: list[AnswerBlock] | None = None,
    calculations: list[CalculationResult] | None = None, citations: list[Citation] | None = None,
    stale: bool = True, ciks: tuple[str, ...] = (DOW_CIK, LYB_CIK),
) -> ResearchAnswer:
    return ResearchAnswer(
        query_id="qry-00000001", outcome="answered",
        blocks=comparison_blocks() if blocks is None else blocks,
        citations=comparison_citations() if citations is None else citations,
        calculations=comparison_calculations() if calculations is None else calculations,
        warnings=[DataWarning(code="STALE_AVAILABILITY", message=GROUPED_NOTICE)] if warnings is None else warnings,
        context=ResearchContext(cap=12, effective=list(ciks), user_selected=list(ciks)),
        freshness=freshness(stale=stale),
        generated_at=datetime(2026, 12, 2, 23, 42, tzinfo=UTC), trace_id="trace-0000000001",
        disclaimer="Factual analysis of SEC filings. Not investment advice.",
        interpretation_notice="Interpretive statements are generated by a language model and are not filing facts.",
    )
