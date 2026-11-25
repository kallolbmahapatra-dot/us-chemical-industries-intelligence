"""Search and write ports of the vector store (F §3 ``VectorStore``; AMB-08 register; spec v2.0.0).

What this module guarantees
    * ``VectorSearchStore`` is the read side used by ``cii.retrieval`` and ``IndexService.verify``.
      Every query result is a ``QueryOutcome``: the points that passed validation plus the
      number of points the store DROPPED (invalid payload, inactive ``doc_status``,
      ``point_id != chunk_id``, malformed point). A dropped point is never returned silently.
    * ``VectorIndexStore`` adds the write operations. Implementations refuse every write unless
      the owner authorized writes to exactly that collection
      (``Settings.qdrant_writes_authorized_for``; ADR-0017 authority gates).
    * ``DenseLayout`` names the two candidate physical layouts of dense units inside a point.
      NEITHER is approved: the physical layout is an open owner gate (ADR-0017 D-02 item 8,
      D06 decision gate §2). ``multivector_maxsim`` (option B1, the first conformance candidate)
      stores one point per canonical chunk with one vector row per dense unit;
      ``single_vector`` stores one point per chunk with exactly one dense unit.

What it does not do
    It does not decide the layout, the candidate K or the score aggregation; it carries the
    layout the index manifest names.

Deviation from F §3: ``query_dense``/``query_lexical`` return a ``QueryOutcome`` (points plus
drop counters) instead of ``list[ScoredPoint]``, so that dropped points are counted.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from pydantic import Field, model_validator

from cii.contracts.base import ContractModel
from cii.contracts.payload import (
    CollectionSpec,
    LexicalQuery,
    PayloadIndexSpec,
    PayloadV1,
    PointRecord,
    ScoredPoint,
    UpsertResult,
)
from cii.contracts.retrieval import RetrievalFilters


class DenseLayout(StrEnum):
    """Candidate physical layouts (open owner gate; neither is approved)."""

    multivector_maxsim = "multivector_maxsim"  # option B1: one row per dense unit, MaxSim
    single_vector = "single_vector"  # exactly one dense unit per chunk


@dataclass(frozen=True, slots=True)
class Bm25Params:
    """Per-query BM25 parameters of the lexical query (H §4.1: ``k = 1.2``, ``b = 0.75``)."""

    k: float = 1.2
    b: float = 0.75

    def __post_init__(self) -> None:
        if not (math.isfinite(self.k) and self.k > 0):
            raise ValueError("BM25 k must be a positive finite number")
        if not (math.isfinite(self.b) and 0 <= self.b <= 1):
            raise ValueError("BM25 b must lie within 0..1")


DEFAULT_BM25 = Bm25Params()


@dataclass(frozen=True, slots=True)
class PointDrops:
    """Points a query returned that were not trusted (each one is counted, never used)."""

    malformed_point: int = 0  # not an object, missing/invalid id or score
    invalid_payload: int = 0  # payload missing or not a valid payload.v1
    id_mismatch: int = 0  # point_id != payload chunk_id (AMB-08 D04)
    inactive_status: int = 0  # doc_status is withdrawn/superseded (AMB-08 D01)

    @property
    def total(self) -> int:
        return self.malformed_point + self.invalid_payload + self.id_mismatch + self.inactive_status

    def __add__(self, other: PointDrops) -> PointDrops:
        return PointDrops(
            malformed_point=self.malformed_point + other.malformed_point,
            invalid_payload=self.invalid_payload + other.invalid_payload,
            id_mismatch=self.id_mismatch + other.id_mismatch,
            inactive_status=self.inactive_status + other.inactive_status,
        )

    def as_details(self) -> dict[str, int]:
        return {
            "malformed_point": self.malformed_point,
            "invalid_payload": self.invalid_payload,
            "id_mismatch": self.id_mismatch,
            "inactive_status": self.inactive_status,
        }


@dataclass(frozen=True, slots=True)
class QueryOutcome:
    """Validated hits in the store's rank order, and what was dropped."""

    points: tuple[ScoredPoint, ...]
    dropped: PointDrops = PointDrops()

    @classmethod
    def empty(cls) -> QueryOutcome:
        return cls(points=())


class MultiVectorPointRecord(ContractModel):
    """A point of the ``multivector_maxsim`` layout: one vector row per dense unit.

    Contract candidate (``cii.contracts.payload`` has only the single-vector ``PointRecord``).
    Rows are in dense-unit ordinal order and all have the same length.
    """

    point_id: UUID
    rows: list[list[float]] = Field(min_length=1)
    payload: PayloadV1

    @model_validator(mode="after")
    def _rows_and_identity(self) -> MultiVectorPointRecord:
        if self.point_id != self.payload.chunk_id:  # AMB-08 D04
            raise ValueError("point_id must equal the payload's chunk_id")
        widths = {len(row) for row in self.rows}
        if len(widths) != 1 or 0 in widths:
            raise ValueError("every row must be a non-empty vector of the same dimension")
        return self


UpsertPoint = PointRecord | MultiVectorPointRecord


@runtime_checkable
class VectorSearchStore(Protocol):
    """Read side (retrieval, verification). No method changes the collection."""

    def query_dense(
        self, collection: str, vector: Sequence[float], filters: RetrievalFilters, limit: int
    ) -> QueryOutcome: ...

    def query_dense_multivector(
        self,
        collection: str,
        rows: Sequence[Sequence[float]],
        filters: RetrievalFilters,
        limit: int,
    ) -> QueryOutcome: ...

    def query_lexical(
        self,
        collection: str,
        query: LexicalQuery,
        filters: RetrievalFilters,
        limit: int,
        *,
        bm25: Bm25Params = DEFAULT_BM25,
    ) -> QueryOutcome: ...

    def count(self, collection: str, filters: RetrievalFilters | None = None) -> int: ...


@runtime_checkable
class VectorIndexStore(VectorSearchStore, Protocol):
    """Read and (gated) write side used by ``cii.indexing``."""

    def server_version(self) -> str: ...

    def collection_info(self, collection: str) -> Mapping[str, Any]: ...

    def retrieve_payloads(
        self, collection: str, point_ids: Sequence[UUID]
    ) -> dict[UUID, Mapping[str, Any]]: ...

    def writes_authorized(self, collection: str) -> bool: ...

    def ensure_collection(self, spec: CollectionSpec, *, layout: DenseLayout) -> None: ...

    def create_payload_indexes(
        self, collection: str, indexes: Sequence[PayloadIndexSpec]
    ) -> None: ...

    def upsert(self, collection: str, points: Sequence[UpsertPoint]) -> UpsertResult: ...

    def set_payload(
        self, collection: str, payload: Mapping[str, Any], point_ids: Sequence[UUID]
    ) -> None: ...

    def delete_points(self, collection: str, point_ids: Sequence[UUID]) -> None: ...

    def drop_collection(self, collection: str) -> None: ...


__all__ = [
    "DEFAULT_BM25",
    "Bm25Params",
    "DenseLayout",
    "MultiVectorPointRecord",
    "PointDrops",
    "QueryOutcome",
    "UpsertPoint",
    "VectorIndexStore",
    "VectorSearchStore",
]
