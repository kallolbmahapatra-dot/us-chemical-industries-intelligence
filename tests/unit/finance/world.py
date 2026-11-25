"""A synthetic issuer world for the finance tests (synthetic data only; no real company values).

``World`` holds fake facts and filings for one or more issuers and builds a fully wired
``DeterministicCalculationEngine`` (in-memory repository, fixed clock, counting ID factory).
``standard_world()`` is the reference issuer whose expected metric values are hand-computed in
``test_engine_metrics.py``:

* calendar fiscal years; 10-K FY2025 (filed 2026-02-20) and FY2024 (filed 2025-02-21);
  10-Q Q1-Q3 FY2026, the latest (Q3, filed 2026-10-30) with balance sheet 2026-09-30;
* FY2025 duration facts 2025-01-01..2025-12-31 and the FY2024 comparatives in the FY2025 10-K
  (the FY2024 10-K reports the same FY2024 values, so no recast).
"""

from __future__ import annotations

import itertools
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

from cii.contracts.calc import CalculationRequest, CalculationResult
from cii.contracts.enums import FactSelectionPolicy, FactStatus
from cii.contracts.facts import FinancialFact, PeriodSpec
from cii.contracts.ids import issuer_id_for
from cii.finance.catalogue import YamlMetricCatalogue
from cii.finance.engine import DeterministicCalculationEngine
from cii.finance.periods import FactBackedPeriodResolver
from cii.finance.repo import CalculationRepository, InMemoryCalculationRepository
from cii.platform.clock import FixedClock
from tests.fakes.finance import (
    FakeFactSelector,
    FakeFactService,
    FakeFilingRegistry,
    make_fact,
    make_filing,
)

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
CIK_A = "0000900001"
CIK_B = "0000900002"
CIK_C = "0000900003"
ISSUER_A = issuer_id_for(CIK_A)
ISSUER_B = issuer_id_for(CIK_B)
ISSUER_C = issuer_id_for(CIK_C)

A_10K_2025 = "0000900001-26-000010"
A_10K_2024 = "0000900001-25-000010"
A_10Q_2026Q1 = "0000900001-26-000100"
A_10Q_2026Q2 = "0000900001-26-000200"
A_10Q_2026Q3 = "0000900001-26-000300"

FY25 = (date(2025, 1, 1), date(2025, 12, 31))
FY24 = (date(2024, 1, 1), date(2024, 12, 31))
FY23 = (date(2023, 1, 1), date(2023, 12, 31))
Q3_26 = (date(2026, 7, 1), date(2026, 9, 30))
Q3_25 = (date(2025, 7, 1), date(2025, 9, 30))
YTD_Q3_26 = (date(2026, 1, 1), date(2026, 9, 30))

LATEST_FY = PeriodSpec(kind="latest_fy")
LATEST_Q = PeriodSpec(kind="latest_quarter")
LATEST_INSTANT = PeriodSpec(kind="latest_instant")

_CATALOGUE: YamlMetricCatalogue | None = None


def catalogue() -> YamlMetricCatalogue:
    """The normative catalogue plus the supplementary metrics (loaded once per process)."""
    global _CATALOGUE
    if _CATALOGUE is None:
        _CATALOGUE = YamlMetricCatalogue.default()
    return _CATALOGUE


class CountingIds:
    """Deterministic ``calc_id`` factory: UUID(int=1), UUID(int=2), ..."""

    def __init__(self, start: int = 1) -> None:
        self._counter = itertools.count(start)

    def __call__(self) -> UUID:
        return UUID(int=next(self._counter))


class World:
    def __init__(self) -> None:
        self.facts = FakeFactService()
        self.registry = FakeFilingRegistry()
        self.selector = FakeFactSelector(self.facts)
        self.clock = FixedClock(NOW)

    # --- data ---------------------------------------------------------------------------------

    def filing(
        self,
        cik: str,
        accession: str,
        form: str,
        filed: date,
        report: date | None,
        **kwargs: object,
    ) -> None:
        self.registry.add(
            make_filing(
                cik=cik, accession=accession, form=form, filed=filed, report=report, **kwargs
            )
        )

    def duration(
        self,
        cik: str,
        tag: str,
        value: int | str | Decimal,
        period: tuple[date, date],
        accession: str,
        filed: date,
        *,
        form: str = "10-K",
        fy: int | None = None,
        fp: str | None = None,
        unit: str = "USD",
        status: FactStatus = FactStatus.active,
    ) -> FinancialFact:
        fact = make_fact(
            cik=cik,
            tag=tag,
            value=value,
            start=period[0],
            end=period[1],
            accession=accession,
            form=form,
            filed=filed,
            fy=fy,
            fp=fp,
            unit=unit,
            status=status,
        )
        self.facts.add(fact)
        return fact

    def instant(
        self,
        cik: str,
        tag: str,
        value: int | str | Decimal,
        end: date,
        accession: str,
        filed: date,
        *,
        form: str = "10-K",
        fy: int | None = None,
        fp: str | None = None,
        unit: str = "USD",
        status: FactStatus = FactStatus.active,
    ) -> FinancialFact:
        fact = make_fact(
            cik=cik,
            tag=tag,
            value=value,
            end=end,
            accession=accession,
            form=form,
            filed=filed,
            fy=fy,
            fp=fp,
            unit=unit,
            status=status,
        )
        self.facts.add(fact)
        return fact

    def remove(self, tag: str, *, cik: str = CIK_A, end: date | None = None) -> None:
        self.facts.facts = [
            f
            for f in self.facts.facts
            if not (f.tag == tag and f.cik == cik and (end is None or f.period_end == end))
        ]

    def replace(
        self,
        tag: str,
        value: int | str,
        *,
        cik: str = CIK_A,
        end: date | None = None,
        accession: str | None = None,
    ) -> None:
        updated = []
        for fact in self.facts.facts:
            if (
                fact.tag == tag
                and fact.cik == cik
                and (end is None or fact.period_end == end)
                and (accession is None or fact.accession_number == accession)
            ):
                fact = fact.model_copy(update={"value_numeric": Decimal(value)})
            updated.append(fact)
        self.facts.facts = updated

    # --- wiring -------------------------------------------------------------------------------

    def engine(
        self,
        repository: CalculationRepository | None = None,
        ids: CountingIds | None = None,
    ) -> DeterministicCalculationEngine:
        return DeterministicCalculationEngine(
            catalogue=catalogue(),
            resolver=self.resolver(),
            selector=self.selector,
            facts=self.facts,
            registry=self.registry,
            repository=repository if repository is not None else InMemoryCalculationRepository(),
            clock=self.clock,
            id_factory=ids or CountingIds(),
        )

    def resolver(self) -> FactBackedPeriodResolver:
        return FactBackedPeriodResolver(self.registry, self.facts)

    def calc(
        self,
        metric_id: str,
        period: PeriodSpec = LATEST_FY,
        *,
        issuer_id: UUID = ISSUER_A,
        policy: FactSelectionPolicy | None = None,
        engine: DeterministicCalculationEngine | None = None,
    ) -> CalculationResult:
        return (engine or self.engine()).calculate(
            CalculationRequest(
                metric_id=metric_id, issuer_id=issuer_id, period=period, selection_policy=policy
            )
        )


def add_standard_issuer(world: World) -> None:
    """Issuer A (see the module docstring); every v1 metric is computable."""
    c = CIK_A
    k25, k24 = date(2026, 2, 20), date(2025, 2, 21)
    world.filing(c, A_10K_2025, "10-K", k25, FY25[1])
    world.filing(c, A_10K_2024, "10-K", k24, FY24[1])
    world.filing(c, A_10Q_2026Q1, "10-Q", date(2026, 5, 1), date(2026, 3, 31))
    world.filing(c, A_10Q_2026Q2, "10-Q", date(2026, 7, 31), date(2026, 6, 30))
    world.filing(c, A_10Q_2026Q3, "10-Q", date(2026, 10, 30), date(2026, 9, 30))

    durations_fy = {
        "Revenues": (1_000_000_000, 800_000_000),
        "CostOfRevenue": (600_000_000, 500_000_000),
        "GrossProfit": (400_000_000, 300_000_000),
        "OperatingIncomeLoss": (150_000_000, 100_000_000),
        "NetIncomeLoss": (90_000_000, 60_000_000),
        "NetCashProvidedByUsedInOperatingActivities": (180_000_000, 150_000_000),
        "PaymentsToAcquirePropertyPlantAndEquipment": (70_000_000, 65_000_000),
        "DepreciationDepletionAndAmortization": (50_000_000, 45_000_000),
        "InterestExpense": (30_000_000, 28_000_000),
    }
    for tag, (current, prior) in durations_fy.items():
        world.duration(c, tag, current, FY25, A_10K_2025, k25, fy=2025, fp="FY")
        world.duration(c, tag, prior, FY24, A_10K_2025, k25, fy=2025, fp="FY")
        world.duration(c, tag, prior, FY24, A_10K_2024, k24, fy=2024, fp="FY")
    instants_fy = {
        "Assets": (1_600_000_000, 1_400_000_000),
        "AssetsCurrent": (500_000_000, 450_000_000),
        "LiabilitiesCurrent": (250_000_000, 240_000_000),
        "Liabilities": (800_000_000, 700_000_000),
        "StockholdersEquity": (800_000_000, 700_000_000),
        "LongTermDebt": (400_000_000, 380_000_000),
        "ShortTermBorrowings": (50_000_000, 40_000_000),
    }
    for tag, (current, prior) in instants_fy.items():
        world.instant(c, tag, current, FY25[1], A_10K_2025, k25, fy=2025, fp="FY")
        world.instant(c, tag, prior, FY24[1], A_10K_2025, k25, fy=2025, fp="FY")
        world.instant(c, tag, prior, FY24[1], A_10K_2024, k24, fy=2024, fp="FY")

    q3 = date(2026, 10, 30)
    world.duration(
        c, "Revenues", 300_000_000, Q3_26, A_10Q_2026Q3, q3, form="10-Q", fy=2026, fp="Q3"
    )
    world.duration(
        c, "Revenues", 240_000_000, Q3_25, A_10Q_2026Q3, q3, form="10-Q", fy=2026, fp="Q3"
    )
    world.duration(
        c, "Revenues", 850_000_000, YTD_Q3_26, A_10Q_2026Q3, q3, form="10-Q", fy=2026, fp="Q3"
    )
    q_instants = {
        "AssetsCurrent": 520_000_000,
        "LiabilitiesCurrent": 400_000_000,
        "StockholdersEquity": 860_000_000,
        "LongTermDebtNoncurrent": 380_000_000,
        "LongTermDebtCurrent": 20_000_000,
        "CommercialPaper": 30_000_000,
        "Assets": 1_700_000_000,
        "Liabilities": 840_000_000,
    }
    for tag, value in q_instants.items():
        world.instant(c, tag, value, Q3_26[1], A_10Q_2026Q3, q3, form="10-Q", fy=2026, fp="Q3")
    # Q2 10-Q: only the facts the period resolver needs for its label.
    world.duration(
        c,
        "Revenues",
        280_000_000,
        (date(2026, 4, 1), date(2026, 6, 30)),
        A_10Q_2026Q2,
        date(2026, 7, 31),
        form="10-Q",
        fy=2026,
        fp="Q2",
    )
    world.duration(
        c,
        "Revenues",
        220_000_000,
        (date(2025, 4, 1), date(2025, 6, 30)),
        A_10Q_2026Q2,
        date(2026, 7, 31),
        form="10-Q",
        fy=2026,
        fp="Q2",
    )


def standard_world() -> World:
    world = World()
    add_standard_issuer(world)
    return world


__all__ = [
    "A_10K_2024",
    "A_10K_2025",
    "A_10Q_2026Q3",
    "CIK_A",
    "CIK_B",
    "CIK_C",
    "FY24",
    "FY25",
    "ISSUER_A",
    "ISSUER_B",
    "ISSUER_C",
    "LATEST_FY",
    "LATEST_INSTANT",
    "LATEST_Q",
    "NOW",
    "CountingIds",
    "World",
    "add_standard_issuer",
    "catalogue",
    "standard_world",
]
