"""The registry conformance suite over the in-memory stores and ``InMemoryObjectStore``."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

import pytest

from cii.contracts.enums import StorageProvider
from cii.contracts.ids import issuer_id_for
from cii.registry.repo import InMemoryArtifactStore, InMemoryFilingStore
from tests.fakes.objectstore import InMemoryObjectStore
from tests.unit.registry.conformance import Backend, RegistryConformance


class TestInMemoryRegistry(RegistryConformance):
    @pytest.fixture
    def backend(self, tmp_path: Path) -> Backend:
        filings = InMemoryFilingStore()
        objects = InMemoryObjectStore()

        def add_issuer(cik: str, _name: str) -> UUID:
            issuer_id = issuer_id_for(cik)
            filings.register_issuer(issuer_id, cik)
            return issuer_id

        def replace_object(key: str, data: bytes) -> None:
            _old, content_type, codec = objects._objects[key]
            objects._objects[key] = (data, content_type, codec)

        return Backend(
            filing_store=filings,
            artifact_store=InMemoryArtifactStore(),
            objects=objects,
            provider=StorageProvider.local,
            bucket="cii-artifacts",
            add_issuer=add_issuer,
            replace_object=replace_object,
        )
