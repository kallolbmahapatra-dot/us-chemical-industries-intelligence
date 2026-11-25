"""``InMemoryCalculationRepository`` against the shared conformance suite, plus link validation."""

from __future__ import annotations

from uuid import UUID

import pytest

from cii.finance.models import CalcInputLink
from cii.finance.repo import CalculationRepository, InMemoryCalculationRepository
from tests.unit.finance.repo_conformance import CalculationRepositoryConformance, engine_outputs


class TestInMemoryCalculationRepository(CalculationRepositoryConformance):
    def make_repository(self) -> CalculationRepository:
        return InMemoryCalculationRepository()


def test_an_input_link_binds_exactly_one_of_fact_and_calculation() -> None:
    with pytest.raises(ValueError, match="exactly one"):
        CalcInputLink(role="x")
    with pytest.raises(ValueError, match="exactly one"):
        CalcInputLink(role="x", fact_id=UUID(int=1), input_calc_id=UUID(int=2))


def test_links_must_name_trace_inputs_once_each() -> None:
    result, links = engine_outputs()[0]
    repository = InMemoryCalculationRepository()
    with pytest.raises(ValueError, match="unique"):
        repository.insert_once(result, [*links, links[0]])
    with pytest.raises(ValueError, match="input of the trace"):
        repository.insert_once(result, [CalcInputLink(role="ghost", fact_id=UUID(int=1))])


def test_a_nested_link_must_reference_a_stored_calculation() -> None:
    outputs = engine_outputs()
    ratio, links = next((r, ls) for r, ls in outputs if r.metric_id == "debt_to_equity_v1")
    with pytest.raises(ValueError, match="stored calculation"):
        InMemoryCalculationRepository().insert_once(ratio, links)
