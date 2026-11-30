"""``InMemoryIndexRepository`` against the shared conformance suite (PostgreSQL: integration)."""

from __future__ import annotations

from uuid import UUID, uuid4

from cii.indexing.repo import IndexRepository, InMemoryIndexRepository
from tests.unit.indexing.repo_conformance import IndexRepositoryConformance


class TestInMemoryIndexRepository(IndexRepositoryConformance):
    def make_repo(self) -> IndexRepository:
        self._repo = InMemoryIndexRepository()
        self._documents: dict[UUID, set[UUID]] = {}
        return self._repo

    def seed_documents(self, spec: dict[str, int]) -> dict[str, tuple[UUID, list[UUID]]]:
        seeded: dict[str, tuple[UUID, list[UUID]]] = {}
        for key, count in spec.items():
            artifact = uuid4()
            chunks = [uuid4() for _ in range(count)]
            self._documents[artifact] = set(chunks)
            seeded[key] = (artifact, chunks)
        return seeded

    def seed_corpus(self, corpus_manifest_id: UUID, artifact_ids: list[UUID]) -> None:
        self._repo.seed_corpus(
            corpus_manifest_id, {artifact: self._documents[artifact] for artifact in artifact_ids}
        )


def test_the_in_memory_repository_satisfies_the_protocol() -> None:
    assert isinstance(InMemoryIndexRepository(), IndexRepository)
