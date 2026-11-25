"""Qdrant payload ``payload.v1`` and the vector-store port models (F §3, F §7; AMB-08 register).

The payload is the AMB-08 ``payload.v1`` (owner decisions D01-D04, D09-D11; proposed collection
specification v2.0.0), which overrides the H §4.2 table where they differ:

* the accession key is ``accession_number`` (not ``accession``);
* ``normalized_artifact_id`` is required;
* ``section_title`` and ``heading_path`` live only inside ``locator``;
* ``report_period_end_int`` and ``fiscal_year`` are OMITTED when unknown, never stored as null, so
  that a missing value can never match a range or equality filter;
* ``doc_status`` is ``active`` / ``withdrawn`` / ``superseded`` and only ``active`` is retrievable;
* provenance echo fields are not stored.

The point ID equals the canonical ``chunk_id`` (D04). The physical layout of dense units inside a
point (ADR-0017 D-02 item 8: multivector/MaxSim is only the first conformance candidate) is an
open gate, so ``PointRecord`` carries the single named dense vector of F §3 / H §4.1.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Final, Literal
from uuid import UUID

from pydantic import Field, JsonValue, model_validator

from cii.contracts.base import ContractModel, VerbatimContractModel
from cii.contracts.documents import Locator
from cii.contracts.enums import ChunkContentType, DocStatus, FormFamily, LexicalMode, VectorDistance
from cii.contracts.filing import archive_directory_url
from cii.contracts.ids import CIK, Accession, ArchiveUrl, Sha256, issuer_id_for

PAYLOAD_SCHEMA_VERSION: Final = "payload.v1"
DENSE_VECTOR_NAME: Final = "dense"  # H §4.1

# Keys that are omitted from the stored payload when their value is None (AMB-08 D02, D10, D11).
OPTIONAL_PAYLOAD_KEYS: Final = ("issuer_names", "report_period_end_int", "fiscal_year")


def yyyymmdd(value: date) -> int:
    """A date as the integer ``YYYYMMDD`` (AMB-08 D02)."""
    return value.year * 10000 + value.month * 100 + value.day


def date_from_yyyymmdd(value: int) -> date:
    """The date of an integer ``YYYYMMDD``; ``ValueError`` if it is not a calendar date."""
    if isinstance(value, bool) or not isinstance(value, int) or not 10000101 <= value <= 99991231:
        raise ValueError("expected an integer YYYYMMDD")
    return date(value // 10000, value // 100 % 100, value % 100)


class PayloadV1(VerbatimContractModel):
    """One Qdrant point payload (``payload.v1``). ``text`` and ``lexical_text`` are verbatim."""

    payload_schema_version: Literal["payload.v1"] = PAYLOAD_SCHEMA_VERSION
    chunk_id: UUID  # = point ID
    filing_id: UUID
    normalized_artifact_id: UUID
    # every catalogued issuer linked to the filing; one element except for co-registrant filings
    issuer_ids: list[UUID] = Field(min_length=1)
    ciks: list[CIK] = Field(min_length=1)  # cik10 of the same issuers, same order
    issuer_names: list[str] | None = None  # display; header filer names in header order
    archive_cik: CIK  # the verified archive CIK used in the URLs below
    accession_number: Accession
    form: str
    form_family: FormFamily
    is_amendment: bool
    filing_date_int: int  # YYYYMMDD
    report_period_end_int: int | None = None  # YYYYMMDD; key omitted when None
    fiscal_year: int | None = None  # derived for periodic reports only; key omitted when None
    section_code: str
    content_type: ChunkContentType
    chunker_id: str
    locator: Locator
    text: str  # verbatim chunk text (no header): the only text ever quoted
    text_sha256: Sha256
    lexical_text: str  # retrieval-only; never cited
    embed_text_sha256: Sha256
    sec_document_url: ArchiveUrl
    sec_filing_index_url: ArchiveUrl
    doc_status: DocStatus

    @model_validator(mode="after")
    def _payload_rules(self) -> PayloadV1:
        if len(set(self.issuer_ids)) != len(self.issuer_ids):
            raise ValueError("issuer_ids must be unique")
        # "Aligned" is checkable because issuer IDs are deterministic (conventions §2.2).
        if self.issuer_ids != [issuer_id_for(cik) for cik in self.ciks]:
            raise ValueError("ciks must be the cik10 of issuer_ids, in the same order")
        if self.issuer_names is not None and not self.issuer_names:
            raise ValueError("issuer_names is omitted (None) rather than stored empty")
        date_from_yyyymmdd(self.filing_date_int)
        if self.report_period_end_int is not None:
            date_from_yyyymmdd(self.report_period_end_int)
        # Every CII-built Archive URL lies in the directory of the verified archive CIK (G §2.1).
        directory = archive_directory_url(self.archive_cik, self.accession_number)
        if not (
            self.sec_document_url.startswith(directory)
            and self.sec_filing_index_url.startswith(directory)
        ):
            raise ValueError("SEC URLs must lie in the archive directory of archive_cik")
        return self

    def to_qdrant_payload(self) -> dict[str, Any]:
        """The JSON object stored in Qdrant: absent optional keys are omitted, not null.

        Only the top-level keys of ``OPTIONAL_PAYLOAD_KEYS`` are omitted; ``locator`` keeps its
        nulls so that it validates as a ``Locator`` when read back.
        """
        payload = self.model_dump(mode="json")
        for key in OPTIONAL_PAYLOAD_KEYS:
            if payload[key] is None:
                del payload[key]
        return payload

    @classmethod
    def from_qdrant_payload(cls, payload: dict[str, Any]) -> PayloadV1:
        """Validate a payload read back from Qdrant (missing optional keys become None)."""
        return cls.model_validate(payload)


# --- Vector-store port models (F §3 ``VectorStore``) -----------------------------------------


class PayloadIndexSpec(ContractModel):
    field: str
    kind: Literal["keyword", "integer", "bool", "text_bm25"]


# AMB-08 D10: the exact required index set (ten filter-driven indexes plus the lexical index).
PAYLOAD_INDEXES_V1: Final[tuple[PayloadIndexSpec, ...]] = (
    PayloadIndexSpec(field="issuer_ids", kind="keyword"),
    PayloadIndexSpec(field="form_family", kind="keyword"),
    PayloadIndexSpec(field="is_amendment", kind="bool"),
    PayloadIndexSpec(field="filing_date_int", kind="integer"),
    PayloadIndexSpec(field="report_period_end_int", kind="integer"),
    PayloadIndexSpec(field="fiscal_year", kind="integer"),
    PayloadIndexSpec(field="section_code", kind="keyword"),
    PayloadIndexSpec(field="content_type", kind="keyword"),
    PayloadIndexSpec(field="accession_number", kind="keyword"),
    PayloadIndexSpec(field="doc_status", kind="keyword"),
    PayloadIndexSpec(field="lexical_text", kind="text_bm25"),
)


class CollectionSpec(ContractModel):
    """Input of ``VectorStore.ensure_collection`` (H §4.1): one collection per index."""

    collection: str = Field(min_length=1)
    dense_vector_name: str = DENSE_VECTOR_NAME
    dense_size: int = Field(gt=0)  # the measured embedding dimension
    distance: VectorDistance = VectorDistance.cosine
    lexical_mode: LexicalMode = LexicalMode.qdrant_fulltext_bm25
    lexical_config: dict[str, JsonValue] = Field(default_factory=dict)
    payload_indexes: list[PayloadIndexSpec] = Field(
        default_factory=lambda: list(PAYLOAD_INDEXES_V1)
    )
    on_disk: bool = False  # H §4.1 storage rule (sizing check, H §4.6)


class PointRecord(ContractModel):
    """One point to upsert: ID, dense vector and payload."""

    point_id: UUID
    vector: list[float] = Field(min_length=1)
    payload: PayloadV1

    @model_validator(mode="after")
    def _point_id_is_chunk_id(self) -> PointRecord:
        if self.point_id != self.payload.chunk_id:  # AMB-08 D04
            raise ValueError("point_id must equal the payload's chunk_id")
        return self


class UpsertResult(ContractModel):
    upserted: int = Field(ge=0)


class ScoredPoint(ContractModel):
    """One hit of ``VectorStore.query_dense`` / ``query_lexical``."""

    point_id: UUID
    score: float
    payload: PayloadV1


class LexicalQuery(ContractModel):
    """A lexical query against ``lexical_text`` (BM25 full-text, AMB-08 D07)."""

    text: str = Field(min_length=1)


__all__ = [
    "DENSE_VECTOR_NAME",
    "OPTIONAL_PAYLOAD_KEYS",
    "PAYLOAD_INDEXES_V1",
    "PAYLOAD_SCHEMA_VERSION",
    "CollectionSpec",
    "LexicalQuery",
    "PayloadIndexSpec",
    "PayloadV1",
    "PointRecord",
    "ScoredPoint",
    "UpsertResult",
    "date_from_yyyymmdd",
    "yyyymmdd",
]
