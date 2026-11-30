"""``FakeVectorStoreInspector``: in-memory read-only ``VectorStoreInspector``."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from cii.contracts.enums import ErrorCode
from cii.contracts.errors import IndexingError


class FakeVectorStoreInspector:
    def __init__(
        self,
        *,
        server_version: str = "1.20.2",
        collections: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        self._server_version = server_version
        self._collections = dict(collections or {})

    def server_version(self) -> str:
        return self._server_version

    def collection_info(self, collection: str) -> Mapping[str, Any]:
        if collection not in self._collections:
            raise IndexingError(
                ErrorCode.INDEX_NOT_READY,
                retryable=False,
                user_message="The configured Qdrant collection does not exist.",
                details={"provider": "fake", "failure": "collection_missing"},
            )
        return self._collections[collection]
