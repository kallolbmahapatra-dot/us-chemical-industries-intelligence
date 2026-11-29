"""``IndexServiceImpl``: index manifests, resumable builds, verification and the serving switch.

Implements ``cii.indexing.api.IndexService`` (F §2.7; H §3, §4.4; AMB-08 D04-D06, D10, D12;
ADR-0017 D-02; spec v2.0.0 §7 — proposed).

Guarantees
    * Live-operation gate: ``create_index``, ``build``, ``retire(drop_collection=True)`` and
      ``refresh_payload_issuers`` are refused with ``INDEX_NOT_READY`` / ``writes_not_authorized``
      before any provider is contacted unless the owner authorized writes to exactly that
      collection (the store checks again before every request).
    * Collection names are ``cii_{env}_{index_id}`` with the single environment slug ``prod``
      (AMB-08 D05) unless configured otherwise; naming is not authorization.
    * ``dense_config`` records the generation identity (provider, exact model id, dimension,
      preprocessing / serializer / planner versions, tokenizer, layout, generation). Vectors of
      another model, dimension or dense-unit generation are never mixed into an index: a plan
      of another planner/serializer/tokenizer version fails its entry, and an embedding result
      whose model id or dimension differs from the manifest stops the build before any upsert.
    * ``enqueue_work_items`` only writes ``pending`` entries (no provider).
    * ``build`` is resumable (only ``pending``/``failed`` entries are processed). A chunk is
      dense-ready only when its plan is ``planned`` and EVERY unit has a validated vector; an
      ``unprocessable`` plan fails the entry with the plan's reason code and nothing is indexed
      densely (no partial readiness, no truncation; ADR-0017 D-02 items 5 and 7).
    * Physical layout is an OPEN owner gate (ADR-0017 D-02 item 8) and is chosen per manifest:
      ``multivector_maxsim`` (option B1, first conformance candidate: one point per chunk, one row
      per dense unit) or ``single_vector`` (exactly one unit per chunk; a chunk with more units
      fails with ``layout_single_vector_multi_unit``). Neither is approved.
    * ``verify`` compares the point count with the upserted entries, re-derives a deterministic
      sample of payloads from the registry (metadata and ``text_sha256``) and measures corpus
      retrieval readiness (G §6.5); only a fully consistent index becomes ``ready``.
    * ``filing.index_status`` follows the SERVING index only (D.7.1): ``activate`` and every
      ``build`` of the active serving index set ``succeeded`` for a filing once every chunk of
      the serving chunker has an ``upserted`` entry (``processing_versions.serving_index`` names
      the index) and ``failed`` when an entry failed; builds of other indexes change nothing.

Not done here
    The H §3 canary re-embedding check (the canary-hash procedure is not specified for the IIT
    service yet) and the H §4.6 sizing check; both remain for the owner-approved build runbook.
"""

from __future__ import annotations

import logging
import math
import random
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from pydantic import ValidationError

from cii.contracts.completeness import UNEMBEDDABLE_REASONS, IndexCompleteness, completeness_of
from cii.contracts.documents import Chunk, ChunkText, DenseUnitPlan
from cii.contracts.enums import (
    ChunkIndexStatus,
    ErrorCode,
    IndexStatus,
    PipelineStage,
    StageStatus,
)
from cii.contracts.errors import CIIError, IndexingError
from cii.contracts.filing import CorpusReadiness, Filing, FilingQuery, ProcessingVersions
from cii.contracts.ids import IndexId, dense_unit_id_for, sha256_hex
from cii.contracts.indexing import (
    IndexBuildSummary,
    IndexManifestRecord,
    IndexScope,
    IndexSpec,
    IndexVerification,
)
from cii.contracts.payload import (
    PAYLOAD_INDEXES_V1,
    PAYLOAD_SCHEMA_VERSION,
    CollectionSpec,
    PayloadV1,
    PointRecord,
)
from cii.indexing.models import DenseConfig, EntryResult, IndexManifest
from cii.indexing.payload import PayloadBuildError, build_payload, ordered_issuers
from cii.indexing.repo import IndexRepository
from cii.ingestion.api import ChunkQuery, ChunkTextReader, DenseUnitPlanner
from cii.platform.clock import Clock
from cii.platform.models.embedding_batch import EmbeddingBatchResult, EmbeddingPurpose
from cii.platform.vectorstore.qdrant_schema import server_version_supported
from cii.platform.vectorstore.qdrant_schema_v2 import validate_collection_schema_v2
from cii.platform.vectorstore.qdrant_search import checked_collection
from cii.platform.vectorstore.search_port import (
    DenseLayout,
    MultiVectorPointRecord,
    UpsertPoint,
    VectorIndexStore,
)
from cii.registry.api import ArtifactRegistry, FilingIssuerLinks, FilingRegistry
from cii.sec.api import SecUrls

_log = logging.getLogger(__name__)
_RETRY_STATUSES = (ChunkIndexStatus.pending, ChunkIndexStatus.failed)
_BUILDABLE = (IndexStatus.building, IndexStatus.ready)
_UNEMBEDDABLE_REASONS = UNEMBEDDABLE_REASONS


@runtime_checkable
class IndexEmbedder(Protocol):
    """What the build needs from ``BatchingEmbedder`` (all-or-nothing, order-preserving)."""

    def embed(
        self, inputs: Sequence[str], *, purpose: EmbeddingPurpose
    ) -> EmbeddingBatchResult: ...


@dataclass(frozen=True, slots=True)
class IndexingConfig:
    """Composition-root configuration. ``layout`` has no default: it is an open owner gate."""

    layout: DenseLayout
    preprocessing_version: str
    serializer_version: str
    planner_version: str
    tokenizer_id: str | None
    token_budget: int | None = None
    provider: str = "iit"
    environment_slug: str = "prod"  # AMB-08 D05: the single CII environment
    generation: int = 1
    build_batch_chunks: int = 32
    verify_sample_size: int = 50

    def __post_init__(self) -> None:
        if self.build_batch_chunks < 1 or self.verify_sample_size < 1 or self.generation < 1:
            raise ValueError("batch size, sample size and generation must be positive")

    def collection_name(self, index_id: str) -> str:
        return checked_collection(f"cii_{self.environment_slug}_{index_id}")


def _error(code: ErrorCode, failure: str, message: str, **details: Any) -> IndexingError:
    return IndexingError(
        code, retryable=False, user_message=message, details={"failure": failure, **details}
    )


def _not_ready(failure: str, message: str, **details: Any) -> IndexingError:
    return _error(ErrorCode.INDEX_NOT_READY, failure, message, **details)


def _not_authorized(collection: str) -> IndexingError:
    return _not_ready(
        "writes_not_authorized",
        "Writes to this Qdrant collection are not authorized.",
        collection=collection,
    )


def _batches(items: Sequence[UUID], size: int) -> Iterator[list[UUID]]:
    for start in range(0, len(items), size):
        yield list(items[start : start + size])


def _finite(vector: Sequence[float], dimension: int) -> bool:
    return len(vector) == dimension and all(
        isinstance(value, float | int) and math.isfinite(value) for value in vector
    )


@dataclass
class _Prepared:
    chunk: Chunk
    plan: DenseUnitPlan
    payload: PayloadV1


class IndexServiceImpl:
    """``IndexService`` over an ``IndexRepository`` and a gated ``VectorIndexStore``."""

    def __init__(
        self,
        *,
        repo: IndexRepository,
        store: VectorIndexStore,
        embedder: IndexEmbedder,
        planner: DenseUnitPlanner,
        chunks: ChunkQuery,
        texts: ChunkTextReader,
        filings: FilingRegistry,
        links: FilingIssuerLinks,
        artifacts: ArtifactRegistry,
        urls: SecUrls,
        clock: Clock,
        config: IndexingConfig,
    ) -> None:
        self._repo = repo
        self._store = store
        self._embedder = embedder
        self._planner = planner
        self._chunks = chunks
        self._texts = texts
        self._filings = filings
        self._links = links
        self._artifacts = artifacts
        self._urls = urls
        self._clock = clock
        self._config = config

    # -- manifests ----------------------------------------------------------------------------

    def _manifest(self, index_id: IndexId) -> IndexManifest:
        manifest = self._repo.get_manifest(index_id)
        if manifest is None:
            raise _not_ready("index_unknown", "The index does not exist.", index_id=index_id)
        return manifest

    def get_index(self, index_id: IndexId) -> IndexManifestRecord:
        return self._manifest(index_id).record

    def dense_config(self, index_id: IndexId) -> DenseConfig:
        return self._manifest(index_id).dense_config

    def configured_dense_config(self) -> DenseConfig:
        """The dense identity a new index of this deployment would record (model fields from the
        configured embedding are not part of it; compare generation-defining fields only)."""
        config = self._config
        return DenseConfig(
            provider=config.provider,
            model_id="configured",
            dimension=1,
            preprocessing_version=config.preprocessing_version,
            serializer_version=config.serializer_version,
            planner_version=config.planner_version,
            tokenizer_id=config.tokenizer_id,
            layout=config.layout,
            generation=config.generation,
            token_budget=config.token_budget,
        )

    def serving_index(self) -> IndexManifestRecord:
        manifest = self._repo.serving_manifest()
        if manifest is None:
            raise _not_ready("no_serving_index", "No serving index is active.")
        return manifest.record

    def _dense_config(self, spec: IndexSpec) -> DenseConfig:
        config = self._config
        return DenseConfig(
            provider=config.provider,
            model_id=spec.embedding_model_id,
            dimension=spec.embedding_dim,
            preprocessing_version=config.preprocessing_version,
            serializer_version=config.serializer_version,
            planner_version=config.planner_version,
            tokenizer_id=config.tokenizer_id,
            layout=config.layout,
            generation=config.generation,
            token_budget=config.token_budget,
        )

    @staticmethod
    def _same_spec(manifest: IndexManifest, spec: IndexSpec, dense: DenseConfig) -> bool:
        record = manifest.record
        return (
            record.purpose is spec.purpose
            and record.chunker_id == spec.chunker_id
            and record.corpus_manifest_id == spec.corpus_manifest_id
            and record.embedding_model_id == spec.embedding_model_id
            and record.embedding_dim == spec.embedding_dim
            and record.embedding_canary_hash == spec.embedding_canary_hash
            and record.distance is spec.distance
            and record.lexical_mode is spec.lexical_mode
            and record.lexical_config == spec.lexical_config
            and record.payload_schema_version == spec.payload_schema_version
            and manifest.dense_config == dense
        )

    def create_index(self, spec: IndexSpec) -> IndexManifestRecord:
        """Create the collection, its eleven payload indexes and the manifest (gated)."""
        collection = self._config.collection_name(spec.index_id)
        dense = self._dense_config(spec)
        existing = self._repo.get_manifest(spec.index_id)
        if existing is not None:
            if self._same_spec(existing, spec, dense):
                return existing.record
            raise _not_ready(
                "index_exists_with_other_spec",
                "An index with this id exists with a different specification.",
                index_id=spec.index_id,
            )
        if spec.payload_schema_version != PAYLOAD_SCHEMA_VERSION:
            raise _not_ready("payload_schema_unsupported", "Only payload.v1 is supported.")
        if not self._store.writes_authorized(collection):
            raise _not_authorized(collection)
        version = self._store.server_version()
        if not server_version_supported(version):
            raise _not_ready(
                "server_version_unsupported", "The Qdrant server version is not supported."
            )
        self._store.ensure_collection(
            CollectionSpec(
                collection=collection,
                dense_size=spec.embedding_dim,
                distance=spec.distance,
                lexical_mode=spec.lexical_mode,
                lexical_config=spec.lexical_config,
            ),
            layout=dense.layout,
        )
        self._store.create_payload_indexes(collection, PAYLOAD_INDEXES_V1)
        report = validate_collection_schema_v2(
            self._store.collection_info(collection), expected_layout=dense.layout.value
        )
        if not report.ok:
            raise _not_ready(
                "schema_mismatch",
                "The collection read-back does not match the proposed v2.0.0 contract.",
                collection=collection,
                failures="; ".join(report.failures),
            )
        record = IndexManifestRecord(
            index_id=spec.index_id,
            qdrant_collection=collection,
            purpose=spec.purpose,
            chunker_id=spec.chunker_id,
            corpus_manifest_id=spec.corpus_manifest_id,
            embedding_model_id=spec.embedding_model_id,
            embedding_dim=spec.embedding_dim,
            embedding_canary_hash=spec.embedding_canary_hash,
            distance=spec.distance,
            lexical_mode=spec.lexical_mode,
            lexical_config=spec.lexical_config,
            payload_schema_version=spec.payload_schema_version,
            qdrant_server_version=version,
            status=IndexStatus.building,
            is_serving_active=False,
            point_count=None,
            corpus_documents_total=None,
            corpus_documents_ready=None,
            coverage_measured_at=None,
            created_at=self._clock.now(),
            ready_at=None,
            retired_at=None,
        )
        manifest = IndexManifest(record=record, dense_config=dense)
        if not self._repo.insert_manifest(manifest):  # a concurrent create won the race
            return self._manifest(spec.index_id).record
        return record

    # -- work items and builds ----------------------------------------------------------------

    def _scope_chunks(self, manifest: IndexManifest, filing_ids: Sequence[UUID]) -> list[UUID]:
        chunk_ids: list[UUID] = []
        for filing_id in dict.fromkeys(filing_ids):
            chunk_ids.extend(
                chunk.chunk_id
                for chunk in self._chunks.chunks_for_filing(filing_id, manifest.record.chunker_id)
            )
        return list(dict.fromkeys(chunk_ids))

    def enqueue_work_items(self, index_id: IndexId, filing_ids: Sequence[UUID]) -> int:
        manifest = self._manifest(index_id)
        if manifest.record.status is IndexStatus.retired:
            raise _not_ready("index_retired", "The index is retired.", index_id=index_id)
        return self._repo.enqueue(index_id, self._scope_chunks(manifest, filing_ids))

    def build(self, index_id: IndexId, scope: IndexScope) -> IndexBuildSummary:
        manifest = self._manifest(index_id)
        if manifest.record.status not in _BUILDABLE:
            raise _not_ready("index_not_buildable", "The index cannot be built.", index_id=index_id)
        if not self._store.writes_authorized(manifest.collection):
            raise _not_authorized(manifest.collection)
        scope_ids: list[UUID] | None = None
        if scope.filing_ids:
            scope_ids = self._scope_chunks(manifest, scope.filing_ids)
            self._repo.enqueue(index_id, scope_ids)
        todo = [
            entry.chunk_id
            for entry in self._repo.entries(index_id, statuses=_RETRY_STATUSES, chunk_ids=scope_ids)
        ]
        filings: set[UUID] = set(scope.filing_ids)
        for batch in _batches(todo, self._config.build_batch_chunks):
            filings |= self._build_batch(manifest, batch)
        self._record_filing_index_status(index_id, filings)
        counts = self._repo.status_counts(index_id, chunk_ids=scope_ids)
        return IndexBuildSummary(
            index_id=index_id,
            filings=len(filings),
            chunks_total=sum(counts.values()) - counts[ChunkIndexStatus.deleted],
            upserted=counts[ChunkIndexStatus.upserted],
            failed=counts[ChunkIndexStatus.failed],
            pending=counts[ChunkIndexStatus.pending] + counts[ChunkIndexStatus.embedded],
        )

    def _plan_problem(self, dense: DenseConfig, plan: DenseUnitPlan, text: ChunkText) -> str | None:
        if plan.status == "unprocessable":
            return plan.reason.value
        if (
            plan.planner_version != dense.planner_version
            or plan.serializer_version != dense.serializer_version
            or plan.tokenizer_id != dense.tokenizer_id
            or (dense.token_budget is not None and plan.token_budget != dense.token_budget)
        ):
            return "dense_plan_generation_mismatch"
        if dense.layout is DenseLayout.single_vector and len(plan.units) != 1:
            return "layout_single_vector_multi_unit"
        for unit in plan.units:
            if unit.dense_unit_id != dense_unit_id_for(
                plan.chunk_id, plan.planner_version, unit.ordinal
            ):
                return "dense_unit_identity_mismatch"
            if sha256_hex(unit.input_text) != unit.input_sha256:
                return "dense_unit_input_hash_mismatch"
            if not unit.input_text.strip() or "\x00" in unit.input_text:
                return "dense_unit_input_empty"
            if unit.span_end > len(text.text):
                return "dense_unit_span_invalid"
        return None

    def _document_url(self, chunk: Chunk, filing: Filing) -> str:
        reason: str | None = None
        url: str | None = None
        try:
            artifact = self._artifacts.get(chunk.source_artifact_id)
            if filing.archive_cik is None:
                reason = "archive_cik_unverified"
            elif not artifact.document_name:
                reason = "document_name_missing"
            else:
                url = self._urls.document(
                    filing.archive_cik, filing.accession_number, artifact.document_name
                )
        except (CIIError, ValueError):
            reason = "document_url_unavailable"
        if reason is not None or url is None:
            raise PayloadBuildError(reason or "document_url_unavailable")
        return url

    def _filing_map(self, filing_ids: set[UUID]) -> dict[UUID, Filing]:
        found: dict[UUID, Filing] = {}
        for filing_id in sorted(filing_ids, key=str):
            try:
                found[filing_id] = self._filings.get_filing(filing_id)
            except CIIError:
                continue
        return found

    def _build_batch(self, manifest: IndexManifest, chunk_ids: list[UUID]) -> set[UUID]:
        results: dict[UUID, EntryResult] = {}

        def fail(chunk_id: UUID, code: str) -> None:
            results[chunk_id] = EntryResult(
                chunk_id=chunk_id, status=ChunkIndexStatus.failed, error_code=code
            )

        prepared: list[_Prepared] = []
        filing_ids: set[UUID] = set()
        try:
            chunks = {chunk.chunk_id: chunk for chunk in self._chunks.get_chunks(chunk_ids)}
            texts = {text.chunk_id: text for text in self._texts.read(list(chunks))}
            plans = {plan.chunk_id: plan for plan in self._planner.plans_for(list(chunks))}
            filing_ids = {chunk.filing_id for chunk in chunks.values()}
            filings = self._filing_map(filing_ids)
            links = self._links.issuer_ids_for(sorted(filing_ids, key=str))
        except CIIError as exc:
            for chunk_id in chunk_ids:
                fail(chunk_id, exc.code.value)
            self._repo.record_results(manifest.index_id, list(results.values()))
            return filing_ids
        for chunk_id in chunk_ids:
            chunk = chunks.get(chunk_id)
            text = texts.get(chunk_id)
            if chunk is None or text is None:
                fail(chunk_id, "chunk_missing" if chunk is None else "chunk_text_missing")
                continue
            plan = plans.get(chunk_id)
            if plan is None:
                try:
                    plan = self._planner.plan(chunk, text)
                except CIIError as exc:
                    fail(chunk_id, exc.code.value)
                    continue
            problem = self._plan_problem(manifest.dense_config, plan, text)
            if problem is not None:
                fail(chunk_id, problem)
                continue
            filing = filings.get(chunk.filing_id)
            if filing is None:
                fail(chunk_id, "filing_missing")
                continue
            try:
                payload = build_payload(
                    chunk=chunk,
                    text=text,
                    filing=filing,
                    issuer_ids=links.get(chunk.filing_id, []),
                    document_url=self._document_url(chunk, filing),
                )
            except PayloadBuildError as exc:
                fail(chunk_id, exc.reason)
                continue
            prepared.append(_Prepared(chunk=chunk, plan=plan, payload=payload))
        stop: IndexingError | None = None
        if prepared:
            stop = self._embed_and_upsert(manifest, prepared, results)
        self._repo.record_results(
            manifest.index_id, [results[chunk_id] for chunk_id in chunk_ids if chunk_id in results]
        )
        if stop is not None:
            raise stop
        return filing_ids

    def _embed_and_upsert(
        self,
        manifest: IndexManifest,
        prepared: list[_Prepared],
        results: dict[UUID, EntryResult],
    ) -> IndexingError | None:
        """Embed every unit, validate, upsert; returns an error that must stop the build."""
        record = manifest.record

        def fail_all(code: str) -> None:
            for item in prepared:
                results[item.chunk.chunk_id] = EntryResult(
                    chunk_id=item.chunk.chunk_id, status=ChunkIndexStatus.failed, error_code=code
                )

        inputs = [unit.input_text for item in prepared for unit in item.plan.units]
        embedded: EmbeddingBatchResult | None = None
        error: IndexingError | None = None
        try:
            embedded = self._embedder.embed(inputs, purpose="embedding_index")
        except IndexingError as exc:
            error = exc
        if error is not None:
            fail_all(error.code.value)
            # Dimension changes stop the build (H §3); other failures are retried next build.
            return error if error.code is ErrorCode.EMBED_DIM_MISMATCH else None
        assert embedded is not None
        if embedded.model_id != record.embedding_model_id:
            fail_all("embedding_model_mismatch")
            return _error(
                ErrorCode.EMBED_FAILED,
                "embedding_model_mismatch",
                "The embedding model differs from the index manifest; vectors are never mixed.",
                index_id=record.index_id,
            )
        if embedded.dimension != record.embedding_dim or len(embedded.vectors) != len(inputs):
            fail_all(ErrorCode.EMBED_DIM_MISMATCH.value)
            return _error(
                ErrorCode.EMBED_DIM_MISMATCH,
                "dimension_mismatch",
                "The embedding dimension differs from the index manifest.",
                index_id=record.index_id,
            )
        points: list[UpsertPoint] = []
        upserting: list[UUID] = []
        cursor = 0
        for item in prepared:
            rows = [
                list(vector) for vector in embedded.vectors[cursor : cursor + len(item.plan.units)]
            ]
            cursor += len(item.plan.units)
            if not all(_finite(row, record.embedding_dim) for row in rows):
                results[item.chunk.chunk_id] = EntryResult(
                    chunk_id=item.chunk.chunk_id,
                    status=ChunkIndexStatus.failed,
                    error_code="invalid_vector",
                )
                continue  # all-or-nothing per chunk: no partial readiness
            point: UpsertPoint
            try:
                if manifest.dense_config.layout is DenseLayout.multivector_maxsim:
                    point = MultiVectorPointRecord(
                        point_id=item.chunk.chunk_id, rows=rows, payload=item.payload
                    )
                else:
                    point = PointRecord(
                        point_id=item.chunk.chunk_id, vector=rows[0], payload=item.payload
                    )
            except ValidationError:
                results[item.chunk.chunk_id] = EntryResult(
                    chunk_id=item.chunk.chunk_id,
                    status=ChunkIndexStatus.failed,
                    error_code="invalid_point",
                )
                continue
            points.append(point)
            upserting.append(item.chunk.chunk_id)
        if not points:
            return None
        try:
            self._store.upsert(record.qdrant_collection, points)
        except IndexingError as exc:
            error = exc
        if error is not None:
            for chunk_id in upserting:
                results[chunk_id] = EntryResult(
                    chunk_id=chunk_id, status=ChunkIndexStatus.failed, error_code=error.code.value
                )
            return error  # the store is down or refused: stop, the build resumes later
        indexed_at = self._clock.now()
        for chunk_id in upserting:
            results[chunk_id] = EntryResult(
                chunk_id=chunk_id, status=ChunkIndexStatus.upserted, indexed_at=indexed_at
            )
        return None

    # -- verification and lifecycle -----------------------------------------------------------

    def _expected_payload(self, chunk: Chunk, filing: Filing, text: ChunkText) -> PayloadV1 | None:
        links = self._links.issuer_ids_for([filing.filing_id]).get(filing.filing_id, [])
        try:
            return build_payload(
                chunk=chunk,
                text=text,
                filing=filing,
                issuer_ids=links,
                document_url=self._document_url(chunk, filing),
            )
        except PayloadBuildError:
            return None

    def verify(self, index_id: IndexId) -> IndexVerification:
        manifest = self._manifest(index_id)
        collection = manifest.collection
        point_count = self._store.count(collection)
        upserted = [
            entry.chunk_id
            for entry in self._repo.entries(index_id, statuses=[ChunkIndexStatus.upserted])
        ]
        size = min(self._config.verify_sample_size, len(upserted))
        sample = sorted(random.Random(index_id).sample(upserted, size), key=str) if size else []
        payloads = self._store.retrieve_payloads(collection, sample)
        chunks = (
            {chunk.chunk_id: chunk for chunk in self._chunks.get_chunks(sample)} if sample else {}
        )
        texts = {text.chunk_id: text for text in self._texts.read(list(chunks))} if chunks else {}
        filings = self._filing_map({chunk.filing_id for chunk in chunks.values()})
        payload_mismatches = text_mismatches = 0
        for chunk_id in sample:
            raw = payloads.get(chunk_id)
            chunk, text = chunks.get(chunk_id), texts.get(chunk_id)
            stored: PayloadV1 | None = None
            if raw is not None:
                try:
                    stored = PayloadV1.from_qdrant_payload(dict(raw))
                except ValidationError:
                    stored = None
            if stored is None or chunk is None or text is None:
                payload_mismatches += 1
                continue
            if (
                sha256_hex(stored.text) != chunk.text_sha256
                or stored.text_sha256 != chunk.text_sha256
            ):
                text_mismatches += 1
            filing = filings.get(chunk.filing_id)
            expected = self._expected_payload(chunk, filing, text) if filing else None
            if expected is None or expected.to_qdrant_payload() != stored.to_qdrant_payload():
                payload_mismatches += 1
        now = self._clock.now()
        counts = self._repo.corpus_readiness(index_id)
        readiness = (
            CorpusReadiness(
                corpus_manifest_id=counts.corpus_manifest_id,
                index_id=index_id,
                verified_documents=counts.verified_documents,
                retrieval_ready_documents=counts.retrieval_ready_documents,
                not_ready=counts.not_ready,
                measured_at=now,
            )
            if counts is not None
            else None
        )
        ok = point_count == len(upserted) and payload_mismatches == 0 and text_mismatches == 0
        self._repo.set_verification(
            index_id,
            point_count=point_count,
            corpus_documents_total=counts.verified_documents if counts else None,
            corpus_documents_ready=counts.retrieval_ready_documents if counts else None,
            measured_at=now,
        )
        # Ready only for a complete build: nothing pending or embedded-but-not-stored, and at least
        # one point (review finding 2026-11-30: a build cut short verified as "ok" with 0 points).
        entry_counts = self._repo.status_counts(index_id)
        incomplete = entry_counts[ChunkIndexStatus.pending] + entry_counts[ChunkIndexStatus.embedded]
        if ok and not incomplete and upserted and manifest.record.status is IndexStatus.building:
            self._repo.set_status(index_id, IndexStatus.ready, ready_at=now)
        return IndexVerification(
            index_id=index_id,
            point_count=point_count,
            expected_point_count=len(upserted),
            sampled_points=len(sample),
            payload_mismatches=payload_mismatches,
            text_hash_mismatches=text_mismatches,
            readiness=readiness,
            ok=ok,
            verified_at=now,
        )

    def activate(self, index_id: IndexId) -> None:
        self._manifest(index_id)
        self._repo.activate(index_id)
        chunk_ids = [entry.chunk_id for entry in self._repo.entries(index_id)]
        chunks = self._chunks.get_chunks(chunk_ids) if chunk_ids else []
        self._record_filing_index_status(index_id, {chunk.filing_id for chunk in chunks})
        self._clear_stale_index_status(index_id)

    def entry_summary(self, index_id: IndexId) -> dict[str, Any]:
        """Counts of the index's chunk entries by status, failures by reason code, and the filings
        whose chunks are upserted (the activation gate reads this; never writes)."""
        self._manifest(index_id)
        entries = list(self._repo.entries(index_id))
        by_status: dict[str, int] = {}
        failed_by_reason: dict[str, int] = {}
        upserted_chunks: list[UUID] = []
        for entry in entries:
            by_status[entry.status.value] = by_status.get(entry.status.value, 0) + 1
            if entry.status is ChunkIndexStatus.failed:
                reason = str(entry.error_code) if entry.error_code is not None else "unknown"
                failed_by_reason[reason] = failed_by_reason.get(reason, 0) + 1
            elif entry.status is ChunkIndexStatus.upserted:
                upserted_chunks.append(entry.chunk_id)
        chunks = self._chunks.get_chunks(upserted_chunks) if upserted_chunks else []
        return {
            "by_status": by_status,
            "failed_by_reason": failed_by_reason,
            "unembeddable_reasons": sorted(str(r) for r in _UNEMBEDDABLE_REASONS),
            "filings_with_points": sorted({str(chunk.filing_id) for chunk in chunks}),
        }

    def _clear_stale_index_status(self, index_id: IndexId) -> None:
        """A filing marked indexed for ANOTHER index is not searchable in this one: set it back to
        ``pending`` (review finding 2026-11-30). ``research_readiness`` and ``only_indexed`` read the
        filing's index status, so without this, switching the serving index (or rolling back to the
        previous one) left issuers research-ready whose questions retrieve nothing."""
        for filing in self._filings.list_filings(FilingQuery(only_indexed=True)):
            if filing.processing_versions.serving_index != index_id:
                self._filings.set_stage_status(filing.filing_id, PipelineStage.index, StageStatus.pending)

    def _record_filing_index_status(self, index_id: IndexId, filing_ids: Iterable[UUID]) -> None:
        """D.7.1 ``Indexing -> Indexed | IndexFailed``, for the active serving index only."""
        manifest = self._repo.get_manifest(index_id)
        if manifest is None or not manifest.record.is_serving_active:
            return
        for filing_id in sorted(set(filing_ids), key=str):
            chunk_ids = self._scope_chunks(manifest, [filing_id])
            if not chunk_ids:
                continue
            entries = self._repo.entries(index_id, chunk_ids=chunk_ids)
            upserted = sum(1 for e in entries if e.status is ChunkIndexStatus.upserted)
            # A chunk the approved planner can never embed (D-02 item 7: no truncation) is a
            # property of the text, not a failure of the build. One such chunk (e.g. a single
            # 600-token sentence in a 250-chunk 10-K) must not keep the whole filing out of
            # research; every other chunk is searchable. Configuration gaps, embedding and
            # storage failures still fail the filing.
            unembeddable = sum(
                1
                for e in entries
                if e.status is ChunkIndexStatus.failed and e.error_code in _UNEMBEDDABLE_REASONS
            )
            counts = self._repo.status_counts(index_id, chunk_ids=chunk_ids)
            if upserted and upserted + unembeddable == len(chunk_ids):
                self._filings.set_stage_status(
                    filing_id,
                    PipelineStage.index,
                    StageStatus.succeeded,
                    versions=ProcessingVersions(serving_index=index_id),
                )
            elif counts[ChunkIndexStatus.failed]:
                self._filings.set_stage_status(filing_id, PipelineStage.index, StageStatus.failed)

    def filing_completeness(self, filing_ids: Sequence[UUID]) -> dict[UUID, IndexCompleteness]:
        """Per filing: how many of its serving-chunker chunks are searchable in the serving index.

        Empty when no index is serving. Computed from ``chunk_index_entry`` -- the rows ``verify``
        reconciles with the Qdrant point count -- so filing status, chunk counts and the serving
        index agree by construction.
        """
        manifest = self._repo.serving_manifest()
        if manifest is None:
            return {}
        out: dict[UUID, IndexCompleteness] = {}
        for filing_id in dict.fromkeys(filing_ids):
            chunk_ids = self._scope_chunks(manifest, [filing_id])
            entries = self._repo.entries(manifest.record.index_id, chunk_ids=chunk_ids) if chunk_ids else []
            out[filing_id] = completeness_of(
                manifest.record.index_id,
                len(chunk_ids),
                ((entry.status.value, entry.error_code) for entry in entries),
            )
        return out

    def retire(self, index_id: IndexId, *, drop_collection: bool) -> None:
        manifest = self._manifest(index_id)
        if manifest.record.is_serving_active:
            raise _not_ready(
                "serving_index_active",
                "Activate another serving index before retiring the active one.",
                index_id=index_id,
            )
        if drop_collection:
            if not self._store.writes_authorized(manifest.collection):
                raise _not_authorized(manifest.collection)
            self._store.drop_collection(manifest.collection)
        self._repo.set_status(index_id, IndexStatus.retired, retired_at=self._clock.now())

    def refresh_payload_issuers(self, filing_ids: Sequence[UUID]) -> int:
        """Set ``issuer_ids``/``ciks`` of the filings' points after ``filing_issuer`` changes."""
        unique = list(dict.fromkeys(filing_ids))
        if not unique:
            return 0
        manifests = [m for m in self._repo.list_manifests() if m.record.status in _BUILDABLE]
        for manifest in manifests:
            if not self._store.writes_authorized(manifest.collection):
                raise _not_authorized(manifest.collection)
        links = self._links.issuer_ids_for(unique)
        updated = 0
        unresolved = 0
        for filing_id in unique:
            try:
                filing = self._filings.get_filing(filing_id)
                issuer_ids, ciks = ordered_issuers(filing, links.get(filing_id, []))
            except (CIIError, PayloadBuildError):
                unresolved += 1
                continue
            for manifest in manifests:
                chunk_ids = self._scope_chunks(manifest, [filing_id])
                upserted = [
                    entry.chunk_id
                    for entry in self._repo.entries(
                        manifest.index_id,
                        statuses=[ChunkIndexStatus.upserted],
                        chunk_ids=chunk_ids,
                    )
                ]
                if not upserted:
                    continue
                self._store.set_payload(
                    manifest.collection,
                    {"issuer_ids": [str(issuer) for issuer in issuer_ids], "ciks": ciks},
                    upserted,
                )
                updated += len(upserted)
        if unresolved:
            # The other filings were refreshed; these keep their previous issuers until fixed.
            raise _not_ready(
                "issuer_links_unresolved",
                "Some filings have no resolvable issuer links; their points were not changed.",
                filings=unresolved,
                updated=updated,
            )
        return updated


__all__ = ["IndexEmbedder", "IndexServiceImpl", "IndexingConfig"]
