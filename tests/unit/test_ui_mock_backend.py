"""The mock backend must satisfy the same contract the real one is specified to, for every operation."""

from __future__ import annotations

import pytest

from api_contract.models import (
    ComparisonRequest,
    FilingFilters,
    IssuerFilters,
    PeriodSelector,
    Provenance,
    ResearchRequest,
    SeriesRequest,
)
from api_contract.routes import OPERATIONS
from app.api.client import VisitorSession
from app.api.errors import ApiNotFoundError, ApiValidationError
from app.api.mock import data
from app.api.mock.finance import CATALOGUE
from tests.ui_support import make_client

C1, C2, C9 = "0099000101", "0099000102", "0099000109"


def test_every_documented_operation_has_a_mock_handler():
    _, mock, _ = make_client()
    for op in OPERATIONS:
        assert hasattr(mock, f"_h_{op.operation_id}"), op.operation_id


def test_every_response_is_labelled_demo_fixture_with_a_notice():
    client, _, _ = make_client()
    v = VisitorSession()
    client.accept_advisory(v, client.get_advisory().data.version)
    fetched = [
        client.get_health(), client.get_capabilities(), client.get_dashboard(), client.get_system_status(), client.get_advisory(),
        client.list_issuers(), client.get_facets(), client.get_issuer(C1), client.list_filings(), client.list_metrics(),
        client.compare(ComparisonRequest(ciks=[C1, C2], metric_ids=["revenue"])),
        client.get_series(SeriesRequest(cik=C1, metric_ids=["revenue"])),
    ]
    for f in fetched:
        assert f.meta.provenance == Provenance.DEMO_FIXTURE and f.meta.notice and "Synthetic" in f.meta.notice


def test_synthetic_identifiers_cannot_collide_with_real_ones():
    assert all(s.ticker.endswith("-DEMO") and 99_000_100 < int(s.cik) < 99_000_200 and "(Demo)" in s.name for s in data.SEEDS)


def test_demo_filings_carry_no_sec_links():
    client, _, _ = make_client()
    items = client.list_filings(FilingFilters(limit=100)).data.items
    assert items and all(f.sec_document_url is None and f.sec_index_url is None for f in items)


def test_catalogue_filters():
    client, _, _ = make_client()
    ready = client.list_issuers(IssuerFilters(research_ready=True)).data
    assert ready.total == 18 and all(i.research_ready for i in ready.items)
    foreign = client.list_issuers(IssuerFilters(domicile="foreign")).data.items
    assert foreign and all(not i.domicile.us_domiciled for i in foreign)
    assert all(i.domicile.us_domiciled for i in client.list_issuers(IssuerFilters(domicile="us")).data.items)
    by_class = client.list_issuers(IssuerFilters(classification=["review_required"])).data.items
    assert {i.classification.value for i in by_class} == {"review_required"} and len(by_class) == 2
    assert {i.availability_tier.value for i in client.list_issuers(IssuerFilters(availability_tier=["C"])).data.items} == {"C"}
    assert client.list_issuers(IssuerFilters(q="MRDP")).data.total == 1 and client.list_issuers(IssuerFilters(q="0099000102")).data.total == 1
    assert client.list_issuers(IssuerFilters(q="Halcyon Industrial Products")).data.total == 1  # former name
    assert client.list_issuers(IssuerFilters(has_form=["10-K"], research_ready=True)).data.total >= 1
    assert client.list_issuers(IssuerFilters(sic=["2851"])).data.total == 4  # CBRC, EGCI, LKPG, ORIC


def test_paging_is_consistent_and_complete():
    client, _, _ = make_client()
    p1 = client.list_issuers(IssuerFilters(limit=10)).data
    assert len(p1.items) == 10 and p1.next_cursor == "10" and p1.total == 28
    seen = {i.cik for i in p1.items}
    p2 = client.list_issuers(IssuerFilters(limit=10, cursor=p1.next_cursor)).data
    assert not seen & {i.cik for i in p2.items}
    with pytest.raises(ApiValidationError):
        client.list_issuers(IssuerFilters(cursor="not-a-number"))


def test_unknown_issuer_and_filing_are_not_found():
    client, _, _ = make_client()
    with pytest.raises(ApiNotFoundError):
        client.get_issuer("0000000001")
    with pytest.raises(ApiNotFoundError):
        client.get_filing(C1, "0099000101-26-999999")


def test_filing_lineage_has_hashes_stages_and_sections():
    client, _, _ = make_client()
    tenk = next(f for f in client.list_filings(FilingFilters(cik=[C1], form=["10-K"])).data.items)
    detail = client.get_filing(C1, tenk.accession).data
    assert len(detail.artifacts[0].sha256) == 64 and detail.stages[0].stage == "retrieved" and detail.sections
    sec = client.get_section(C1, tenk.accession, detail.sections[0].section_id).data
    assert "Synthetic" in sec.text and not sec.truncated


def test_comparison_flags_misaligned_periods_and_mixed_currency():
    client, _, _ = make_client()
    same = client.compare(ComparisonRequest(ciks=[C1, C2], metric_ids=["revenue", "gross_margin_fy"])).data
    assert same.consistency.periods_aligned and same.consistency.comparable
    mixed = client.compare(ComparisonRequest(ciks=[C1, C9, "0099000116"], metric_ids=["revenue"])).data  # Dec, Jun FYE and a EUR reporter
    codes = {n.code for n in mixed.consistency.notes}
    assert not mixed.consistency.periods_aligned and "NON_ALIGNED_FISCAL_PERIODS" in codes
    assert not mixed.consistency.currency_consistent and "NON_USD_UNITS" in codes and not mixed.consistency.comparable


def test_every_computed_cell_cites_a_filing_and_every_empty_cell_explains_itself():
    client, _, _ = make_client()
    result = client.compare(ComparisonRequest(ciks=[C1, "0099000114"], metric_ids=[m.id for m in CATALOGUE])).data
    assert len(result.cells) == 2 * len(CATALOGUE)
    for cell in result.cells:
        if cell.status in ("ok", "ok_with_warnings"):
            assert cell.sources and cell.sources[0].accession and cell.value is not None
        else:
            assert cell.value is None and cell.reason
    missing = [c for c in result.cells if c.cik == "0099000114" and c.metric_id == "total_debt_v1"]
    assert missing and missing[0].status == "not_computable" and "not reported" in missing[0].reason


def test_period_selectors_resolve_per_issuer():
    client, _, _ = make_client()
    fy = client.compare(ComparisonRequest(ciks=[C1, C2], metric_ids=["revenue"], period=PeriodSelector(basis="fiscal_year", fiscal_year=2024))).data
    assert {c.period.fiscal_year for c in fy.cells} == {2024}
    q = client.compare(ComparisonRequest(ciks=[C1, C2], metric_ids=["revenue"], period=PeriodSelector(basis="latest_quarter"))).data
    assert all(c.period.fiscal_period.startswith("Q") for c in q.cells)
    with pytest.raises(ValueError):
        PeriodSelector(basis="fiscal_year")


def test_unknown_metric_is_a_validation_error():
    client, _, _ = make_client()
    with pytest.raises(ApiValidationError):
        client.compare(ComparisonRequest(ciks=[C1, C2], metric_ids=["not_a_metric"]))


def test_series_are_ordered_oldest_to_newest_and_growth_is_backend_computed():
    client, _, _ = make_client()
    s = client.get_series(SeriesRequest(cik=C1, metric_ids=["revenue", "revenue_growth_yoy_fy"], periods=5)).data
    labels = [p.period.label for p in s.series[0].points]
    assert labels == ["FY2021", "FY2022", "FY2023", "FY2024", "FY2025"]
    rev = [float(p.value) for p in s.series[0].points]
    growth = [float(p.value) for p in s.series[1].points]
    for i in range(1, 5):  # backend-side consistency of the mock itself
        assert growth[i] == pytest.approx((rev[i] / rev[i - 1] - 1) * 100, abs=0.15)
    quarterly = client.get_series(SeriesRequest(cik=C1, metric_ids=["revenue"], frequency="quarterly", periods=4)).data
    assert len(quarterly.series[0].points) == 4 and quarterly.series[0].points[-1].period.fiscal_period.startswith("Q")


def test_answers_cover_every_outcome_and_statement_kind():
    client, _, _ = make_client(progress_polls=0)
    v = VisitorSession()
    client.accept_advisory(v, client.get_advisory().data.version)

    def ask(q, ciks=(C1, C2), scope="selected"):
        return client.run_research(v, ResearchRequest(question=q, selected_ciks=list(ciks), scope=scope), sleep=lambda s: None).state.result

    risk = ask("What raw-material and energy cost risks are disclosed?")
    assert risk.outcome == "answered" and {b.kind for b in risk.blocks} >= {"fact", "interpretation"} and risk.citations
    fin = ask("Compare gross and operating margins")
    assert {b.kind for b in fin.blocks} >= {"calculation"} and fin.calculations and all(c.inputs for c in fin.calculations)
    guidance = ask("Did the outlook on capital spending change?")
    assert {b.kind for b in guidance.blocks} >= {"contradiction", "missing_evidence"} and guidance.outcome == "partial"
    refused = ask("Should I buy this stock?")
    assert refused.outcome == "refused" and refused.abstention.reason == "policy_refusal" and not refused.blocks
    unknown = ask("What is the colour of the sky?")
    assert unknown.outcome == "abstained" and unknown.abstention.reason == "insufficient_evidence"
    outside = ask("Tell me about Indian pharma companies")
    assert outside.abstention.reason == "out_of_scope"
    none = ask("raw material risks", ciks=())
    assert none.outcome == "abstained" and none.abstention.reason == "no_research_ready_issuer"


def test_industry_scope_applies_the_d04_ordering_and_cap_and_reports_it():
    client, _, _ = make_client(progress_polls=0)
    v = VisitorSession()
    client.accept_advisory(v, client.get_advisory().data.version)
    ans = client.run_research(v, ResearchRequest(question="raw material risks", selected_ciks=[C9], scope="industry"), sleep=lambda s: None).state.result
    ctx = ans.context
    assert ctx.effective[0] == C9 and len(ctx.effective) == 12 and ctx.cap == 12 and len(ctx.added_by_recency) == 11
    assert any(w.code == "EVIDENCE_BROADENED" for w in ans.warnings)


def test_selecting_a_not_ready_issuer_is_reported_as_excluded():
    client, _, _ = make_client(progress_polls=0)
    v = VisitorSession()
    client.accept_advisory(v, client.get_advisory().data.version)
    tier_b = next(i.cik for i in client.list_issuers(IssuerFilters(availability_tier=["B"])).data.items)
    ans = client.run_research(v, ResearchRequest(question="raw material risks", selected_ciks=[C1, tier_b]), sleep=lambda s: None).state.result
    assert [e.reason for e in ans.context.excluded] == ["not_research_ready"] and tier_b not in ans.context.effective


def test_faults_are_injectable_and_raise_the_given_error():
    from app.api.errors import ApiTimeoutError

    client, _, _ = make_client(faults={"listIssuers": lambda: ApiTimeoutError("slow")})
    with pytest.raises(ApiTimeoutError):
        client.list_issuers()
