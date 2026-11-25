"""H §10.6 fact selection: every policy, tag precedence, warnings, conflict and missing."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from cii.contracts.enums import (
    FactSelectionPolicy,
    FactSourceKind,
    FactStatus,
    PeriodBasis,
    PeriodType,
    WarningCode,
)
from cii.contracts.errors import FactsError
from cii.contracts.facts import FactSelectionRequest, FinancialFact, ResolvedPeriod
from cii.contracts.ids import dims_hash, fact_id_for, issuer_id_for
from cii.xbrl.concept_groups import load_concept_groups
from cii.xbrl.repo import InMemoryFactRepository
from cii.xbrl.selector import DeterministicFactSelector, period_matches

CIK = "0000012345"
ISSUER = issuer_id_for(CIK)
GROUPS = load_concept_groups()
T0 = datetime(2026, 11, 20, tzinfo=UTC)
A_ORIG = f"{CIK}-26-000001"  # original 10-K, filed 2026-02-15
A_LATER = f"{CIK}-27-000001"  # next 10-K with a recast comparative, filed 2027-02-15
A_AMEND = f"{CIK}-26-000050"  # 10-K/A, filed 2026-06-01
FY2025 = ResolvedPeriod(
    basis=PeriodBasis.FY,
    period_label="FY2025",
    period_start=date(2025, 1, 1),
    period_end=date(2025, 12, 31),
    basis_accession=A_ORIG,
)


def fact(
    tag: str,
    value: str,
    accession: str,
    filed: date,
    *,
    start: date | None = date(2025, 1, 1),
    end: date = date(2025, 12, 31),
    unit: str = "USD",
    dims: dict[str, str] | None = None,
) -> FinancialFact:
    dh = dims_hash(dims or {})
    return FinancialFact(
        fact_id=fact_id_for(CIK, "us-gaap", tag, unit, start, end, accession, dh),
        issuer_id=ISSUER,
        cik=CIK,
        taxonomy="us-gaap",
        tag=tag,
        is_custom_taxonomy=False,
        unit=unit,
        value_numeric=Decimal(value),
        decimals=None,
        period_type=PeriodType.duration if start else PeriodType.instant,
        period_start=start,
        period_end=end,
        duration_days=(end - start).days + 1 if start else None,
        reported_fiscal_year=None,
        reported_fiscal_period=None,
        form="10-K",
        filed_date=filed,
        accession_number=accession,
        filing_id=None,
        frame=None,
        dimensions=dims or {},
        dims_hash=dh,
        source_kind=FactSourceKind.companyfacts,
        source_artifact_id=issuer_id_for("0000000001"),
        extraction_version="test",
        status=FactStatus.active,
    )


def selector(*facts: FinancialFact) -> tuple[DeterministicFactSelector, InMemoryFactRepository]:
    repo = InMemoryFactRepository()
    repo.upsert_companyfacts(list(facts), now=T0)
    return DeterministicFactSelector(repo, GROUPS), repo


def request(
    group: str,
    policy: FactSelectionPolicy,
    period: ResolvedPeriod = FY2025,
    basis: str | None = None,
) -> FactSelectionRequest:
    return FactSelectionRequest(
        issuer_id=ISSUER, concept_group=group, period=period, policy=policy, basis_accession=basis
    )


ORIGINAL = fact("Revenues", "1000", A_ORIG, date(2026, 2, 15))
AMENDED = fact("Revenues", "1000", A_AMEND, date(2026, 6, 1))
RECAST = fact("Revenues", "1100", A_LATER, date(2027, 2, 15))


def test_report_basis_uses_the_basis_filing() -> None:
    sel, _ = selector(ORIGINAL, RECAST)
    result = sel.select(request("revenue", FactSelectionPolicy.latest_annual_report_basis))
    assert result.reason == "basis_filing" and result.selected == ORIGINAL
    assert [w.code for w in result.warnings] == [WarningCode.RECAST_VALUES]


def test_report_basis_falls_back_to_latest_filed_with_a_recast_warning() -> None:
    sel, _ = selector(ORIGINAL, RECAST)
    result = sel.select(
        request(
            "revenue", FactSelectionPolicy.latest_quarterly_report_basis, basis=f"{CIK}-26-999999"
        )
    )
    assert result.reason == "latest_filed" and result.selected == RECAST
    assert WarningCode.RECAST_VALUES in [w.code for w in result.warnings]


def test_explicit_basis_accession_overrides_the_period_basis() -> None:
    sel, _ = selector(ORIGINAL, RECAST)
    result = sel.select(
        request("revenue", FactSelectionPolicy.latest_annual_report_basis, basis=A_LATER)
    )
    assert result.reason == "basis_filing" and result.selected == RECAST


def test_latest_filed_picks_the_newest_filing() -> None:
    sel, _ = selector(ORIGINAL, AMENDED)
    result = sel.select(request("revenue", FactSelectionPolicy.latest_filed))
    assert result.reason == "latest_filed" and result.selected == AMENDED
    assert result.warnings == []  # same value: no recast


def test_as_originally_reported_picks_the_earliest_filing() -> None:
    sel, _ = selector(RECAST, ORIGINAL, AMENDED)
    result = sel.select(request("revenue", FactSelectionPolicy.as_originally_reported))
    assert result.reason == "earliest_filed" and result.selected == ORIGINAL
    assert [w.code for w in result.warnings] == [WarningCode.RECAST_VALUES]


def test_tag_precedence_beats_filing_date() -> None:
    legacy = fact("SalesRevenueNet", "990", A_LATER, date(2027, 2, 15))
    sel, _ = selector(legacy, ORIGINAL)
    result = sel.select(request("revenue", FactSelectionPolicy.latest_filed))
    assert result.selected == ORIGINAL
    assert [c.tag for c in result.candidates] == ["Revenues", "SalesRevenueNet"]


def test_a_variant_is_used_only_with_concept_variant_used() -> None:
    profit_loss = fact("ProfitLoss", "55", A_ORIG, date(2026, 2, 15))
    sel, _ = selector(profit_loss)
    result = sel.select(request("net_income", FactSelectionPolicy.latest_annual_report_basis))
    assert result.selected == profit_loss
    assert [w.code for w in result.warnings] == [WarningCode.CONCEPT_VARIANT_USED]
    assert result.warnings[0].issuer_id == ISSUER


def test_two_values_for_the_chosen_tag_in_one_accession_is_a_conflict() -> None:
    a = fact("Revenues", "1000", A_ORIG, date(2026, 2, 15))
    b = fact(
        "Revenues",
        "1001",
        A_ORIG,
        date(2026, 2, 15),
        end=date(2025, 12, 28),
        start=date(2024, 12, 29),
    )
    sel, _ = selector(a, b)
    result = sel.select(request("revenue", FactSelectionPolicy.latest_annual_report_basis))
    assert result.reason == "conflict" and result.selected is None
    assert len(result.candidates) == 2


def test_missing_when_no_fact_matches_and_nothing_is_substituted() -> None:
    quarterly = fact("Revenues", "250", A_ORIG, date(2026, 2, 15), start=date(2025, 10, 1))
    euro = fact("Revenues", "900", A_ORIG, date(2026, 2, 15), unit="EUR")
    segment = fact("Revenues", "500", A_ORIG, date(2026, 2, 15), dims={"srt:Segment": "x:Plastics"})
    other_year = fact(
        "Revenues", "800", A_ORIG, date(2026, 2, 15), start=date(2024, 1, 1), end=date(2024, 12, 31)
    )
    sel, _ = selector(quarterly, euro, segment, other_year)
    result = sel.select(request("revenue", FactSelectionPolicy.latest_filed))
    assert result.reason == "missing" and result.selected is None and result.candidates == []


def test_conflicted_facts_are_never_selected() -> None:
    sel, repo = selector(ORIGINAL)
    repo.upsert_companyfacts([fact("Revenues", "999", A_ORIG, date(2026, 2, 15))], now=T0)
    result = sel.select(request("revenue", FactSelectionPolicy.latest_filed))
    assert result.reason == "missing"


def test_instant_groups_match_on_the_end_date() -> None:
    assets = fact("Assets", "7000", A_ORIG, date(2026, 2, 15), start=None)
    sel, _ = selector(assets)
    period = ResolvedPeriod(
        basis=PeriodBasis.INSTANT,
        period_label="as of 2025-12-31",
        period_start=None,
        period_end=date(2025, 12, 28),
    )
    result = sel.select(request("total_assets", FactSelectionPolicy.latest_filed, period))
    assert result.selected == assets


def test_quarter_basis_uses_the_quarterly_duration_window() -> None:
    q3 = fact(
        "Revenues",
        "250",
        f"{CIK}-25-000300",
        date(2025, 11, 1),
        start=date(2025, 7, 1),
        end=date(2025, 9, 30),
    )
    period = ResolvedPeriod(
        basis=PeriodBasis.Q,
        period_label="Q3 FY2025",
        period_start=date(2025, 7, 1),
        period_end=date(2025, 9, 30),
    )
    assert period_matches(q3, period)
    assert not period_matches(q3, FY2025)
    sel, _ = selector(q3)
    assert sel.select(request("revenue", FactSelectionPolicy.latest_filed, period)).selected == q3


def test_selected_values_are_exact_decimals() -> None:
    exact = fact("Revenues", "123456789012345678.123456789", A_ORIG, date(2026, 2, 15))
    sel, _ = selector(exact)
    selected = sel.select(request("revenue", FactSelectionPolicy.latest_filed)).selected
    assert selected is not None
    assert selected.value_numeric == Decimal("123456789012345678.123456789")


def test_an_unknown_concept_group_is_an_error() -> None:
    sel, _ = selector()
    with pytest.raises(FactsError):
        sel.select(request("not_a_group", FactSelectionPolicy.latest_filed))
