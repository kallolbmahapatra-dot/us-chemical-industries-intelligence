"""Financial results reconcile with SEC source data (Fix 5), on real SEC filings, fully offline.

The application's own path runs end to end -- submissions refresh, Company Facts load through
``CompanyFactsService``, the deterministic fact selector, the period resolver and the calculation
engine behind the Financial analysis page -- over unmodified subsets of real SEC data
(``tests/fixtures/sec/real``). Every expected value below is the value filed with the SEC; the
source (tag, accession) is asserted too, and the headline revenue figures were checked against
the income statements of the filed 10-Ks:

* Dow Inc. FY2025 10-K (0001751788-26-000018): Net sales $39,968M (2025) and $42,964M (2024).
* Air Products FY2025 10-K (0000002969-25-000055): Sales $12,037.3M; fiscal year Oct-Sep.
* Albemarle FY2025 10-K (0000915913-26-000018): Net sales $5,142,733 thousand.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from cii.app_services.catalogue import FinanceAppService
from cii.app_services.composition import (
    Application,
    ObjectStoreBinding,
    Overrides,
    build_application,
)
from cii.app_services.providers import StorageTarget
from cii.config import Settings
from cii.contracts.calc import CalculationResult, PeriodSpec
from cii.contracts.ids import issuer_id_for
from cii.platform.clock import FixedClock
from cii.platform.objectstore.local import LocalObjectStore
from tests.fakes.sec import FakeSecServer, ok_json
from tests.helpers import BASE_ENV, REPO_ROOT

REAL = REPO_ROOT / "tests" / "fixtures" / "sec" / "real"
DOW, APD, ALB = "0001751788", "0000002969", "0000915913"
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)


def _fixture(name: str) -> object:
    return json.loads((REAL / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def finance(tmp_path_factory: pytest.TempPathFactory) -> FinanceAppService:
    tmp = tmp_path_factory.mktemp("recon")
    server = FakeSecServer()
    for cik in (DOW, APD, ALB):
        server.add(f"/submissions/CIK{cik}.json", ok_json(_fixture(f"submissions_CIK{cik}.json")))
        server.add(
            f"/api/xbrl/companyfacts/CIK{cik}.json", ok_json(_fixture(f"companyfacts_CIK{cik}.json"))
        )
    env = {**BASE_ENV, "CII_SEC_EGRESS_AUTHORIZED": "true", "CII_WORK_DIR": str(tmp / "work")}
    env.pop("CII_DATABASE_URL", None)
    app: Application = build_application(
        Settings.from_env(env),
        overrides=Overrides(
            use_database=False,
            sec_transport=server.transport(),
            object_store=ObjectStoreBinding(
                store=LocalObjectStore(tmp / "objects"),
                target=StorageTarget("local", "cii-artifacts"),
                writes_authorized=True,
            ),
            clock=FixedClock(NOW),
        ),
    )
    for cik in (DOW, APD, ALB):
        app.discovery.refresh_issuer(cik)
        app.availability.evaluate(issuer_id_for(cik), download_test=False)
    return FinanceAppService(app.engine, app.metrics, app.catalogue, summary=app.standard_metrics)


def _calc(finance: FinanceAppService, cik: str, metric: str, year: int) -> CalculationResult:
    return finance.calculate(cik, [metric], PeriodSpec(kind="fiscal_year", fiscal_year=year))[0]


def _source(result: CalculationResult, role: str) -> tuple[str, str, Decimal]:
    item = next(i for i in result.trace.inputs if i.role == role)
    assert item.fact is not None, role
    return item.fact.tag, item.fact.accession_number, item.fact.value_numeric


# --- source values ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("cik", "metric", "year", "role", "tag", "accession", "value"),
    [
        (DOW, "revenue_fy", 2025, "revenue", "Revenues", "0001751788-26-000018", "39968000000"),
        # FY2024 comes from that year's own 10-K (its basis filing); the FY2025 10-K repeats it
        (DOW, "revenue_fy", 2024, "revenue", "Revenues", "0001751788-25-000012", "42964000000"),
        (DOW, "cost_of_revenue_fy", 2025, "cost", "CostOfGoodsAndServicesSold", "0001751788-26-000018", "37435000000"),
        (DOW, "total_assets", 2025, "assets", "Assets", "0001751788-26-000018", "58538000000"),
        (DOW, "operating_cash_flow_fy", 2025, "ocf", "NetCashProvidedByUsedInOperatingActivities", "0001751788-26-000018", "1032000000"),
        (DOW, "capex_fy", 2025, "capex", "PaymentsToAcquireProductiveAssets", "0001751788-26-000018", "2479000000"),
        (APD, "revenue_fy", 2025, "revenue", "Revenues", "0000002969-25-000055", "12037300000"),
        (APD, "operating_income_fy", 2025, "op_income", "OperatingIncomeLoss", "0000002969-25-000055", "-877000000"),
        (APD, "net_income_fy", 2025, "ni", "NetIncomeLoss", "0000002969-25-000055", "-394500000"),
        (ALB, "revenue_fy", 2025, "revenue", "Revenues", "0000915913-26-000018", "5142733000"),
        (ALB, "net_income_fy", 2025, "ni", "NetIncomeLoss", "0000915913-26-000018", "-510628000"),
    ],
)
def test_metric_values_are_the_filed_sec_values(  # type: ignore[no-untyped-def]
    finance, cik, metric, year, role, tag, accession, value
) -> None:
    result = _calc(finance, cik, metric, year)
    assert result.value == Decimal(value)
    assert result.unit == "USD"
    assert _source(result, role) == (tag, accession, Decimal(value))


def test_a_september_fiscal_year_is_resolved_to_its_own_dates(finance) -> None:  # type: ignore[no-untyped-def]
    result = _calc(finance, APD, "revenue_fy", 2025)
    assert (result.trace.period_start.isoformat(), result.trace.period_end.isoformat()) == (
        "2024-10-01",
        "2025-09-30",
    )
    latest = finance.calculate(APD, ["revenue_fy"], PeriodSpec(kind="latest_fy"))[0]
    assert latest.trace.period_label == "FY2026"  # the FY2026 10-K was filed on 2026-11-19
    assert latest.value == Decimal(12990900000)


# --- calculations -------------------------------------------------------------------------------


def _close(a: Decimal | None, b: Decimal) -> bool:
    return a is not None and abs(a - b) <= Decimal("1e-24")  # engine: 34 digits; Python: 28


def test_ratios_are_computed_exactly_from_the_filed_values(finance) -> None:  # type: ignore[no-untyped-def]
    growth = _calc(finance, DOW, "revenue_growth_yoy_fy", 2025)
    assert _close(growth.trace.raw_value, Decimal(39968000000) / Decimal(42964000000) - 1)
    margin = _calc(finance, DOW, "gross_margin_fy", 2025)
    assert _close(
        margin.trace.raw_value,
        (Decimal(39968000000) - Decimal(37435000000)) / Decimal(39968000000),
    )
    fcf = _calc(finance, DOW, "free_cash_flow_v1", 2025)
    assert fcf.value == Decimal(1032000000) - Decimal(2479000000)  # negative FCF is kept
    roa = _calc(finance, DOW, "return_on_assets_avg_fy", 2025)
    assert _close(
        roa.trace.raw_value,
        Decimal(-2444000000) / ((Decimal(58538000000) + Decimal(57312000000)) / 2),
    )
    apd = _calc(finance, APD, "operating_margin_fy", 2025)
    assert _close(apd.trace.raw_value, Decimal(-877000000) / Decimal(12037300000))
    # display rounding is applied to the value, never to the trace's raw value
    assert growth.trace.display_value is not None


def test_net_income_falls_back_to_profit_loss_with_a_warning(finance) -> None:  # type: ignore[no-untyped-def]
    # Dow's FY2025 10-K tags no NetIncomeLoss; the approved concept group falls back to ProfitLoss
    # (includes non-controlling interests) and says so -- the value is never silently relabelled.
    result = _calc(finance, DOW, "net_income_fy", 2025)
    assert _source(result, "ni") == ("ProfitLoss", "0001751788-26-000018", Decimal(-2444000000))
    assert result.status.value == "ok_with_warnings" and result.warnings


@pytest.mark.parametrize(
    ("cik", "metric", "reason"),
    [
        (DOW, "operating_income_fy", "CALC_MISSING_INPUT"),  # Dow tags no OperatingIncomeLoss
        (DOW, "total_liabilities", "CALC_MISSING_INPUT"),  # Dow tags no Liabilities total
        (DOW, "cash_conversion_fy", "CALC_NOT_MEANINGFUL"),  # net loss: OCF/NI is not meaningful
        (ALB, "total_liabilities", "CALC_MISSING_INPUT"),
    ],
)
def test_missing_or_meaningless_values_are_reported_never_estimated(  # type: ignore[no-untyped-def]
    finance, cik, metric, reason
) -> None:
    result = _calc(finance, cik, metric, 2025)
    assert result.value is None
    assert [r.value for r in result.reasons] == [reason]


def test_a_restated_value_comes_from_the_latest_filing(finance) -> None:  # type: ignore[no-untyped-def]
    # Albemarle's FY2024 operating cash flow: 702,068 thousand in the FY2024 10-K, re-reported as
    # 687,876 thousand in the FY2025 10-K (0000915913-26-000018). The engine uses the latest filing.
    result = _calc(finance, ALB, "operating_cash_flow_fy", 2024)
    tag, accession, value = _source(result, "ocf")
    assert (tag, accession, value) == (
        "NetCashProvidedByUsedInOperatingActivities",
        "0000915913-26-000018",
        Decimal(687876000),
    )
