"""The engine against an independent SEC truth table (6.7, 2026-12-02), fully offline.

``tests/fixtures/sec/truth/truth_table.v1.json`` holds, for 17 representative chemical issuers and every
fiscal-year and balance-sheet metric of the approved catalogue and its reported-value and substitute
additions, the value computed by ``tools/sec_truth_table.py`` from the unmodified SEC data subsets next to
it. That tool does not import ``cii``: it applies the documented definitions (concept-group precedence,
latest annual report basis, the debt v1 rule, positive denominators) with its own code and ``Decimal``
arithmetic. Each row records the XBRL tag, value, unit, period and accession of every input and the SEC
source URL.

The application's own path runs here -- submissions refresh, Company Facts load, availability, the fact
selector, the period resolver and the calculation engine behind the Financial analysis page -- and every
result must equal its row: the same status, the same value before display rounding (amounts exactly,
ratios to 1e-20), and the same input tags and accessions.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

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
from cii.contracts.enums import CalcStatus
from cii.contracts.ids import issuer_id_for
from cii.platform.clock import FixedClock
from cii.platform.objectstore.local import LocalObjectStore
from tests.fakes.sec import FakeSecServer, ok_json
from tests.helpers import BASE_ENV, REPO_ROOT

TRUTH_DIR = REPO_ROOT / "tests" / "fixtures" / "sec" / "truth"
TRUTH = json.loads((TRUTH_DIR / "truth_table.v1.json").read_text(encoding="utf-8"))
NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
ROWS = TRUTH["rows"]
_STATUS = {
    "value": (CalcStatus.ok, CalcStatus.ok_with_warnings),
    "not_available": (CalcStatus.not_computable,),
    "not_meaningful": (CalcStatus.not_meaningful,),
}


def _fixture(name: str) -> object:
    return json.loads((TRUTH_DIR / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def finance(tmp_path_factory: pytest.TempPathFactory) -> FinanceAppService:
    tmp = tmp_path_factory.mktemp("truth")
    server = FakeSecServer()
    ciks = [issuer["cik"] for issuer in TRUTH["issuers"]]
    for cik in ciks:
        server.add(f"/submissions/CIK{cik}.json", ok_json(_fixture(f"submissions_CIK{cik}.json")))
        server.add(f"/api/xbrl/companyfacts/CIK{cik}.json", ok_json(_fixture(f"companyfacts_CIK{cik}.json")))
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
    for cik in ciks:
        app.discovery.refresh_issuer(cik)
        app.availability.evaluate(issuer_id_for(cik), download_test=False)
    return FinanceAppService(app.engine, app.metrics, app.catalogue, summary=app.standard_metrics)


def _calculate(finance: FinanceAppService, row: dict[str, Any]) -> CalculationResult:
    period = PeriodSpec(kind="fiscal_year", fiscal_year=row["fiscal_year"])
    return finance.calculate(row["cik"], [row["metric"]], period)[0]


@pytest.mark.parametrize("row", ROWS, ids=[f"{r['issuer'][:18]}-{r['metric']}" for r in ROWS])
def test_the_engine_equals_the_independent_sec_value(finance: FinanceAppService, row: dict[str, Any]) -> None:
    result = _calculate(finance, row)
    assert result.status in _STATUS[row["status"]], (row["status"], result.status, result.reasons)
    if row["status"] != "value":
        assert result.value is None
        return
    expected = Decimal(row["value"])
    assert result.value is not None
    if expected == expected.to_integral_value() and abs(expected) >= 1:
        assert result.value == expected
    else:
        assert abs(result.value - expected) <= Decimal("1e-20"), (result.value, expected)
    used = {(i.fact.tag, i.fact.accession_number) for i in result.trace.inputs if i.fact is not None}
    wanted = {(i["tag"], i["accession"]) for i in row["inputs"]}
    assert wanted <= used, (wanted, used)
    assert result.trace.period_end.isoformat() == row["period_end"]


def test_the_truth_table_covers_the_representative_set() -> None:
    issuers = {issuer["cik"] for issuer in TRUTH["issuers"]}
    assert len(issuers) == 17 and len(ROWS) == 17 * 26
    statuses = {row["status"] for row in ROWS}
    assert statuses == {"value", "not_available", "not_meaningful"}
    assert all(row["source_url"].startswith("https://data.sec.gov/api/xbrl/companyfacts/CIK") for row in ROWS)
    for row in ROWS:
        for item in row["inputs"]:
            assert item["unit"] and item["accession"]
            if item["period_start"] is not None:  # fiscal-year facts come from the basis 10-K itself
                assert item["accession"] == row["basis_accession"]


@pytest.mark.parametrize(("cik", "value"), [("0001666700", "60000000"), ("0001530804", "90000000"), ("0000110621", "407834000")])
def test_a_debt_total_without_its_noncurrent_long_term_debt_is_stated_as_understated(
    finance: FinanceAppService, cik: str, value: str
) -> None:
    """DuPont, Tronox and RPM report their non-current long-term debt only as
    LongTermDebtAndCapitalLeaseObligations, which the approved debt definition does not read: the v1 total
    is the current portion and short-term borrowings alone (3,134 / 3,204 / 2,533.5 million omitted). The
    value stays as the definition gives it; the answer says it is understated (owner decision D-19)."""
    from cii.agents.answer import partial_debt_text

    year = next(i["fiscal_year"] for i in TRUTH["issuers"] if i["cik"] == cik)
    for metric in ("total_debt_v1", "debt_to_equity_v1"):
        result = finance.calculate(cik, [metric], PeriodSpec(kind="fiscal_year", fiscal_year=year))[0]
        assert result.value is not None
        assert partial_debt_text(result) is not None and "understated" in (partial_debt_text(result) or "")
    total = finance.calculate(cik, ["total_debt_v1"], PeriodSpec(kind="fiscal_year", fiscal_year=year))[0]
    assert total.value == Decimal(value)


def test_a_complete_debt_total_carries_no_understatement_note(finance: FinanceAppService) -> None:
    from cii.agents.answer import partial_debt_text

    westlake = finance.calculate("0001262823", ["total_debt_v1"], PeriodSpec(kind="fiscal_year", fiscal_year=2025))[0]
    assert westlake.value == Decimal(5584000000) and partial_debt_text(westlake) is None


# --- Dow / LyondellBasell FY2025 and the GAAP operating income boundary (remediation 2026-12-02) ----------

DOW_CIK, LYB_CIK = "0001751788", "0001489393"
_COMPARED = ("revenue_fy", "net_income_fy", "operating_income_fy", "operating_margin_fy", "pretax_income_fy", "pretax_margin_fy")


@pytest.mark.parametrize("cik", [DOW_CIK, LYB_CIK])
def test_the_dow_and_lyondellbasell_comparison_figures_equal_the_sec_rows(finance: FinanceAppService, cik: str) -> None:
    """The figures of the Dow/LyondellBasell comparison (production run 103a7999) against the independent SEC rows:
    each value, the net income concept actually used (ProfitLoss, including noncontrolling interests, for both)
    and the operating income Dow does not report."""
    rows = {r["metric"]: r for r in ROWS if r["cik"] == cik and r["metric"] in _COMPARED}
    assert set(rows) == set(_COMPARED)
    for metric_id, row in rows.items():
        result = _calculate(finance, row)
        assert result.status in _STATUS[row["status"]], (metric_id, result.status)
        if row["status"] == "value":
            assert result.value is not None and abs(result.value - Decimal(row["value"])) <= Decimal("1e-20"), metric_id
    net_income = _calculate(finance, rows["net_income_fy"])
    assert [i.fact.tag for i in net_income.trace.inputs if i.fact is not None] == ["ProfitLoss"]


def test_dow_has_no_gaap_operating_income_so_no_operating_margin(finance: FinanceAppService) -> None:
    rows = {r["metric"]: r for r in ROWS if r["cik"] == DOW_CIK}
    for metric_id in ("operating_income_fy", "operating_margin_fy"):
        result = _calculate(finance, rows[metric_id])
        assert result.status is CalcStatus.not_computable and result.value is None, metric_id
        missing = [i for i in result.trace.inputs if i.fact is None]
        assert [i.concept_group for i in missing] == ["operating_income"], metric_id
    facts = _fixture(f"companyfacts_CIK{DOW_CIK}.json")
    assert "OperatingIncomeLoss" not in facts["facts"]["us-gaap"]  # type: ignore[index]


def test_a_non_gaap_operating_ebit_fact_is_never_used_as_gaap_operating_income(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """Dow reports Operating EBIT (USD 422 million for FY2025), a non-GAAP measure, and no
    us-gaap:OperatingIncomeLoss. Even if an Operating EBIT value were in its Company Facts -- as a company
    extension or under a non-standard us-gaap name -- operating income and operating margin stay not available:
    the approved concept group reads us-gaap:OperatingIncomeLoss only (config/concept_groups.v1.0.yaml)."""
    import copy

    facts = copy.deepcopy(_fixture(f"companyfacts_CIK{DOW_CIK}.json"))
    revenue = facts["facts"]["us-gaap"]["Revenues"]["units"]["USD"]  # type: ignore[index]
    basis = next(f for f in revenue if f["form"] == "10-K" and f["fy"] == 2025 and f.get("fp") == "FY" and f["end"] == "2025-12-31")
    ebit = {**basis, "val": 422000000}
    facts["facts"]["dow"] = {"OperatingEBIT": {"label": "Operating EBIT", "units": {"USD": [ebit]}}}  # type: ignore[index]
    facts["facts"]["us-gaap"]["OperatingEBIT"] = {"label": "Operating EBIT", "units": {"USD": [ebit]}}  # type: ignore[index]
    server = FakeSecServer()
    server.add(f"/submissions/CIK{DOW_CIK}.json", ok_json(_fixture(f"submissions_CIK{DOW_CIK}.json")))
    server.add(f"/api/xbrl/companyfacts/CIK{DOW_CIK}.json", ok_json(facts))
    env = {**BASE_ENV, "CII_SEC_EGRESS_AUTHORIZED": "true", "CII_WORK_DIR": str(tmp_path / "work")}
    env.pop("CII_DATABASE_URL", None)
    app = build_application(
        Settings.from_env(env),
        overrides=Overrides(
            use_database=False,
            sec_transport=server.transport(),
            object_store=ObjectStoreBinding(
                store=LocalObjectStore(tmp_path / "objects"), target=StorageTarget("local", "cii-artifacts"), writes_authorized=True
            ),
            clock=FixedClock(NOW),
        ),
    )
    app.discovery.refresh_issuer(DOW_CIK)
    app.availability.evaluate(issuer_id_for(DOW_CIK), download_test=False)
    finance = FinanceAppService(app.engine, app.metrics, app.catalogue, summary=app.standard_metrics)
    period = PeriodSpec(kind="fiscal_year", fiscal_year=2025)
    for result in finance.calculate(DOW_CIK, ["operating_income_fy", "operating_margin_fy"], period):
        assert result.status is CalcStatus.not_computable and result.value is None, result.metric_id
        assert all(i.fact is None or i.fact.tag != "OperatingEBIT" for i in result.trace.inputs)
    # the pre-tax margin, the labelled substitute, is unchanged
    (pretax,) = finance.calculate(DOW_CIK, ["pretax_margin_fy"], period)
    assert pretax.value is not None and pretax.value.quantize(Decimal("0.0001")) == Decimal("-0.0628")
