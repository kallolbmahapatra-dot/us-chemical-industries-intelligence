"""One behavioural suite for every ``CalculationRepository`` (conventions §3; E §3.7).

Subclasses provide ``make_repository()`` and may override ``prepare(results)`` to create the
parent rows a real database needs (issuer, financial_fact). The in-memory implementation runs in
``tests/unit/finance/test_repo.py``; PostgreSQL runs the same tests in
``tests/integration/test_finance_pg.py`` as the application role ``cii_app``.

The results under test are real engine outputs on the synthetic reference issuer, so the suite
also proves that every shape the engine produces survives a round trip.
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from cii.contracts.calc import CalculationResult
from cii.contracts.enums import CalcStatus, ErrorCode
from cii.finance.models import CalcInputLink
from cii.finance.repo import CalculationRepository, InMemoryCalculationRepository
from tests.unit.finance.world import LATEST_FY, LATEST_INSTANT, World, standard_world


class _Recorder(InMemoryCalculationRepository):
    """Captures what the engine stores, so the suite can replay it into the repository."""

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[CalculationResult, list[CalcInputLink]]] = []

    def insert_once(
        self, result: CalculationResult, inputs: Sequence[CalcInputLink]
    ) -> CalculationResult:
        stored = super().insert_once(result, inputs)
        if stored.calc_id == result.calc_id:
            self.calls.append((result, list(inputs)))
        return stored


def engine_outputs(
    world: World | None = None,
) -> list[tuple[CalculationResult, list[CalcInputLink]]]:
    """``(result, links)`` pairs the engine writes, in insertion order (inner metrics first)."""
    world = world or standard_world()
    world.replace("GrossProfit", 410_000_000)  # adds a cross-check warning with details
    recorder = _Recorder()
    engine = world.engine(repository=recorder)
    world.calc("gross_margin_fy", engine=engine)
    world.calc("operating_margin_fy", engine=engine)
    world.calc("ebitda_oi_plus_da_v1", engine=engine)
    world.calc("debt_to_equity_v1", LATEST_INSTANT, engine=engine)
    world.remove("InterestExpense")
    world.calc("interest_coverage_oi_v1", engine=engine)  # not computable
    world.replace("Revenues", 0)
    world.calc("net_profit_margin_fy", LATEST_FY, engine=engine)  # not meaningful
    return recorder.calls


class CalculationRepositoryConformance:
    """Mixin: define ``make_repository`` in the subclass (a pytest class without ``__init__``)."""

    def make_repository(self) -> CalculationRepository:
        raise NotImplementedError

    def prepare(self, results: Sequence[CalculationResult]) -> None:
        """Create parent rows (issuers, facts) the results reference. No-op in memory."""

    def _stored(
        self,
    ) -> tuple[CalculationRepository, list[tuple[CalculationResult, list[CalcInputLink]]]]:
        outputs = engine_outputs()
        self.prepare([result for result, _ in outputs])
        repository = self.make_repository()
        for result, links in outputs:
            repository.insert_once(result, links)
        return repository, outputs

    def test_insert_returns_the_stored_row_without_citations(self) -> None:
        outputs = engine_outputs()
        self.prepare([result for result, _ in outputs])
        repository = self.make_repository()
        for result, links in outputs:
            stored = repository.insert_once(result, links)
            assert stored == result.model_copy(update={"citations": []})

    def test_statuses_and_values_round_trip_exactly(self) -> None:
        repository, outputs = self._stored()
        statuses = {result.status for result, _ in outputs}
        assert {
            CalcStatus.ok,
            CalcStatus.ok_with_warnings,
            CalcStatus.not_computable,
            CalcStatus.not_meaningful,
        } <= statuses
        for result, _ in outputs:
            loaded = repository.get_by_key(result.calc_key)
            assert loaded is not None
            assert loaded.value == result.value and str(loaded.value) == str(result.value)
            assert loaded.trace == result.trace
            assert loaded.warnings == result.warnings
            assert loaded.reasons == result.reasons == loaded.trace.reasons

    def test_reasons_round_trip_for_results_without_a_value(self) -> None:
        repository, outputs = self._stored()
        expected = {
            "interest_coverage_oi_v1": [ErrorCode.CALC_MISSING_INPUT],
            "net_profit_margin_fy": [ErrorCode.CALC_DIVISION_BY_ZERO],
        }
        for result, _ in outputs:
            loaded = repository.get_by_key(result.calc_key)
            assert loaded is not None
            if result.metric_id in expected:
                assert loaded.reasons == expected[result.metric_id]
            elif result.value is not None:
                assert loaded.reasons == []
            assert repository.get(result.calc_id) == loaded

    def test_insert_is_once_per_calc_key(self) -> None:
        repository, outputs = self._stored()
        original, links = outputs[0]
        again = original.model_copy(update={"calc_id": UUID(int=987654321)})
        stored = repository.insert_once(again, links)
        assert stored.calc_id == original.calc_id
        assert repository.get(UUID(int=987654321)) is None

    def test_input_rows_bind_facts_and_nested_calculations(self) -> None:
        repository, outputs = self._stored()
        ratio, links = next((r, ls) for r, ls in outputs if r.metric_id == "debt_to_equity_v1")
        debt = next(r for r, _ in outputs if r.metric_id == "total_debt_v1")
        rows = repository.inputs(ratio.calc_id)
        assert rows == sorted(links, key=lambda link: link.role)
        assert CalcInputLink(role="debt", input_calc_id=debt.calc_id) in rows
        equity = next(i.fact for i in ratio.trace.inputs if i.role == "equity")
        assert equity is not None
        assert CalcInputLink(role="equity", fact_id=equity.fact_id) in rows

    def test_absent_inputs_have_no_input_row(self) -> None:
        repository, outputs = self._stored()
        missing = next(r for r, _ in outputs if r.metric_id == "interest_coverage_oi_v1")
        assert [row.role for row in repository.inputs(missing.calc_id)] == ["op_income"]

    def test_unknown_keys_and_ids_return_none(self) -> None:
        repository = self.make_repository()
        assert repository.get_by_key("0" * 64) is None
        assert repository.get(UUID(int=5)) is None
        assert repository.inputs(UUID(int=5)) == []
