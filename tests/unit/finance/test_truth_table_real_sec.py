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

