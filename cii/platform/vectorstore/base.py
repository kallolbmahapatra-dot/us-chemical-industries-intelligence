"""Read-only vector store inspection port.

F §3 defines one ``VectorStore`` port that also creates collections, upserts and deletes points
and drops collections. PR #5 is forbidden to perform any of those operations, so it implements
only this read-only subset (``server_version`` is F §3's method; ``collection_info`` returns the
raw collection read-back needed for schema validation). The full ``VectorStore`` port is
implemented with the indexing milestone (M6). See AMB-06 in the implementation document.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class VectorStoreInspector(Protocol):
    def server_version(self) -> str: ...

    def collection_info(self, collection: str) -> Mapping[str, Any]: ...


__all__ = ["VectorStoreInspector"]
