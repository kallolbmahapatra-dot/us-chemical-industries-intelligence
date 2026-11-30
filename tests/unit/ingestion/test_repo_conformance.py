"""The in-memory ingestion repositories against the shared conformance suite."""

from __future__ import annotations

from cii.ingestion.repo import (
    DenseUnitRepository,
    DocumentRepository,
    InMemoryDenseUnitRepository,
    InMemoryDocumentRepository,
)
from tests.unit.ingestion.repo_conformance import DocumentRepositoryConformance


class TestInMemoryRepositories(DocumentRepositoryConformance):
    def make_repositories(self) -> tuple[DocumentRepository, DenseUnitRepository]:
        documents = InMemoryDocumentRepository()
        return documents, InMemoryDenseUnitRepository(documents)
