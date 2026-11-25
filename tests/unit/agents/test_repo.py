"""The in-memory repository against the shared conformance suite."""

from __future__ import annotations

from cii.agents.repo import InMemoryQueryRunRepository, QueryRunRepository
from tests.fakes.agents import DOW
from tests.unit.agents.repo_conformance import QueryRunRepositoryConformance


class TestInMemoryQueryRunRepository(QueryRunRepositoryConformance):
    issuer = DOW

    def make_repo(self) -> QueryRunRepository:
        return InMemoryQueryRunRepository()


def test_implements_the_protocol() -> None:
    assert isinstance(InMemoryQueryRunRepository(), QueryRunRepository)
