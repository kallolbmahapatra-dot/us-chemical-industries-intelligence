"""``InMemoryFactRepository`` passes the shared conformance suite."""

from __future__ import annotations

from uuid import UUID

import pytest

from cii.contracts.ids import issuer_id_for
from cii.xbrl.repo import InMemoryFactRepository
from tests.unit.xbrl.fact_repo_conformance import FactEnv, FactRepositoryConformance


class TestInMemoryFactRepository(FactRepositoryConformance):
    @pytest.fixture
    def env(self) -> FactEnv:
        repo = InMemoryFactRepository()
        return FactEnv(
            repo=repo,
            reader=repo,
            issuer_id=issuer_id_for("0000004242"),
            cik="0000004242",
            artifacts=(UUID(int=1), UUID(int=2)),
        )
