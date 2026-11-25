"""``InMemoryCatalogueRepository`` passes the shared conformance suite."""

from __future__ import annotations

import pytest

from cii.catalogue.repo import CatalogueRepository, InMemoryCatalogueRepository
from tests.unit.catalogue.repo_conformance import CatalogueRepositoryConformance
from tests.unit.catalogue.support import US_CODES


class TestInMemoryCatalogueRepository(CatalogueRepositoryConformance):
    @pytest.fixture
    def repo(self) -> CatalogueRepository:
        return InMemoryCatalogueRepository(US_CODES)
