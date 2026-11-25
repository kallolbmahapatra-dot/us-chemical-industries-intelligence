"""Public interface of ``cii.indexing`` (F §2.7): index manifests and builds.

The index is rebuildable and is never the only copy of anything (F §1). Every operation that
creates or changes a Qdrant collection is refused unless the owner authorized writes to exactly
that collection (``Settings.qdrant_writes_authorized_for``).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable
from uuid import UUID

from cii.contracts.ids import IndexId
from cii.contracts.indexing import (
    IndexBuildSummary,
    IndexManifestRecord,
    IndexScope,
    IndexSpec,
    IndexVerification,
)
from cii.indexing.models import DenseConfig


@runtime_checkable
class IndexService(Protocol):
    def create_index(self, spec: IndexSpec) -> IndexManifestRecord: ...

    def build(self, index_id: IndexId, scope: IndexScope) -> IndexBuildSummary: ...

    def verify(self, index_id: IndexId) -> IndexVerification: ...

    def activate(self, index_id: IndexId) -> None: ...

    def refresh_payload_issuers(self, filing_ids: Sequence[UUID]) -> int: ...

    def retire(self, index_id: IndexId, *, drop_collection: bool) -> None: ...

    def serving_index(self) -> IndexManifestRecord:
        """The active serving index; raises ``INDEX_NOT_READY`` when there is none."""
        ...

    def get_index(self, index_id: IndexId) -> IndexManifestRecord: ...

    def enqueue_work_items(self, index_id: IndexId, filing_ids: Sequence[UUID]) -> int:
        """Create ``pending`` index entries for the filings' chunks (no provider is contacted)."""
        ...

    def dense_config(self, index_id: IndexId) -> DenseConfig:
        """Added by the indexing implementation: the index-generation identity (spec v2.0.0 §7,
        ``index_manifest.dense_config``), including the physical layout the index was built
        with (an open owner gate). Retrieval needs it to query the right vector layout."""
        ...


__all__ = ["DenseConfig", "IndexService"]
