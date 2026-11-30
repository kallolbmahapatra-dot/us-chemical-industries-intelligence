"""``HybridRetrieverImpl``: dense + BM25 hybrid retrieval with chunk roll-up and RRF (H §5, §6).

Implements ``cii.retrieval.api.HybridRetriever`` with the AMB-08 changes (D01 fail-closed status,
D04 point = chunk, D06 roll-up before fusion, D07 Qdrant full-text BM25 over ``lexical_text``,
D09 citations from ``text`` only, D12 IIT query embeddings, RRF as the initial fusion).

Algorithm (one attempt)
    1. Resolve the index (``req.index_id`` or the serving index; it must be ``ready``) and its
       ``dense_config`` (physical layout: an open owner gate, read from the manifest).
    2. Embed the query raw (H §3) through ``BatchingEmbedder`` with purpose ``embedding_query``;
       the model id and dimension must equal the manifest's (vectors are never mixed). Query
       vectors are cached in process (LRU, keyed by SHA-256 of the text and the model id).
    3. Dense (``hybrid``/``dense``) and lexical (``hybrid``/``lexical``) queries with the
       mandatory issuer scope and ``doc_status == active`` (the store drops and counts invalid
       points).
    4. Integrity: a hit whose ``sha256(text) != text_sha256`` is dropped and counted.
    5. Roll dense hits up to canonical chunks (pluggable aggregation, default max) BEFORE fusion,
       then RRF with the H §5 tie-breaks.
    6. Scope and registry check: a hit whose payload names no request-scope issuer, or whose
       accession / form / filing date / archive CIK / index URL disagree with the filing registry,
       is dropped and counted (an index integrity alarm, never silently trusted).
    7. Collapse identical text (latest filing unless a period filter applies), apply the H §6
       relevance rule (lexical coverage >= 0.3 of the query's content terms, or dense score
       >= tau; tau is disabled until calibrated), reserve ``per_issuer_min`` items per issuer,
       cut to ``final_k``.
    8. Sufficiency (H §6): every scope issuer has >= 1 item. If not, broaden ONCE (drop the
       section filter, widen the filing-date range to the corpus window — or remove it when no
       window is configured — and double ``dense_k``/``lexical_k``) and flag
       ``EVIDENCE_BROADENED``. Report-period and fiscal-year filters are kept: broadening them
       would return evidence for a period the question did not ask about.

Errors
    The store being down raises ``QDRANT_UNAVAILABLE`` (from the adapter); a missing serving index
    raises ``INDEX_NOT_READY``. "No evidence" never raises: the result has zero items,
    ``sufficient = False`` and ``RETRIEVAL_EMPTY`` in the reasons.

Not done here
    ``injection_risk`` is set to ``"none"`` meaning "not assessed by retrieval": the
    ``EvidenceSanitizer`` (K §5) assigns the risk before evidence reaches a model.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from uuid import UUID

from cii.contracts.enums import ErrorCode, IndexStatus, WarningCode
from cii.contracts.errors import CIIError, IndexingError
from cii.contracts.filing import Filing, FilingRef
from cii.contracts.ids import canonical_json, sha256_hex
from cii.contracts.indexing import IndexManifestRecord
from cii.contracts.issuer import IssuerRef
from cii.contracts.payload import LexicalQuery, PayloadV1, ScoredPoint, date_from_yyyymmdd, yyyymmdd
from cii.contracts.retrieval import (
    EvidenceSufficiency,
    RetrievalDiagnostics,
    RetrievalFilters,
    RetrievalRequest,
    RetrievalResult,
    RetrievalScores,
    RetrievedChunk,
)
from cii.indexing.api import DenseConfig, IndexService
from cii.platform.vectorstore.search_port import (
    DEFAULT_BM25,
    Bm25Params,
    DenseLayout,
    PointDrops,
    QueryOutcome,
    VectorSearchStore,
)
from cii.registry.api import FilingRegistry
from cii.retrieval.fusion import (
    FusedHit,
    RankedHit,
    ScoreAggregator,
    collapse_duplicates,
    max_score,
    roll_up,
    rrf_fuse,
    select_final,
)
from cii.retrieval.models import RetrievalDropCounts, RetrievalOutcome
from cii.retrieval.ports import ChunkUrlIndex, IssuerDirectory, QueryEmbedder
from cii.retrieval.text import lexical_coverage

_log = logging.getLogger(__name__)
MAX_K = 200  # RetrievalRequest bound for dense_k / lexical_k


@dataclass(frozen=True, slots=True)
class RetrievalConfig:
    relevance_tau: float | None = None  # H §6: disabled until calibrated on the dev subset (M6)
    lexical_coverage_min: float = 0.3
    corpus_window: tuple[date, date] | None = None  # broadening target for filing dates
    query_cache_size: int = 512
    aggregate: ScoreAggregator = max_score  # D06 item 6: an open gate

    def __post_init__(self) -> None:
        if not 0 <= self.lexical_coverage_min <= 1:
            raise ValueError("lexical_coverage_min must lie within 0..1")
        if self.query_cache_size < 0:
            raise ValueError("query_cache_size must not be negative")


@dataclass
class _Counters:
    values: dict[str, int] = field(default_factory=dict)

    def add(self, name: str, count: int = 1) -> None:
        if count:
            self.values[name] = self.values.get(name, 0) + count

    def store(self, drops: PointDrops) -> None:
        for name, count in drops.as_details().items():
            self.add(name, count)

    def model(self) -> RetrievalDropCounts:
        return RetrievalDropCounts(**self.values)


@dataclass
class _Attempt:
    final: list[FusedHit]
    dense_candidates: int
    lexical_candidates: int
    fused_candidates: int
    collapsed: int
    sufficiency: EvidenceSufficiency


def _not_ready(failure: str, message: str, **details: Any) -> IndexingError:
    return IndexingError(
        ErrorCode.INDEX_NOT_READY,
        retryable=False,
        user_message=message,
        details={"failure": failure, **details},
    )


class HybridRetrieverImpl:
    """``HybridRetriever``: writes no table (only an in-process URL index); never follows text."""

    def __init__(
        self,
        *,
        index_service: IndexService,
        store: VectorSearchStore,
        embedder: QueryEmbedder,
        filings: FilingRegistry,
        directory: IssuerDirectory | None = None,
        url_index: ChunkUrlIndex | None = None,
        config: RetrievalConfig | None = None,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._indexes = index_service
        self._store = store
        self._embedder = embedder
        self._filings = filings
        self._directory = directory
        self._url_index = url_index
        self._config = config or RetrievalConfig()
        self._monotonic = monotonic
        self._cache: OrderedDict[tuple[str, str], tuple[float, ...]] = OrderedDict()
        self._cache_lock = threading.Lock()

    # -- public -------------------------------------------------------------------------------

    def retrieve(self, req: RetrievalRequest) -> RetrievalResult:
        return self.retrieve_detailed(req).result

    def retrieve_detailed(self, req: RetrievalRequest) -> RetrievalOutcome:
        started = self._monotonic()
        request_hash = sha256_hex(canonical_json(req.model_dump(mode="json")))
        manifest, dense = self._resolve_index(req)
        vector = self._query_vector(req.query_text, manifest) if req.mode != "lexical" else None
        counters = _Counters()
        filings: dict[UUID, Filing | None] = {}
        attempt = self._attempt(req, manifest, dense, vector, counters, filings)
        broadened = False
        if not attempt.sufficiency.sufficient:
            attempt = self._attempt(self._broaden(req), manifest, dense, vector, counters, filings)
            broadened = True
        items = self._items(req, manifest.index_id, attempt.final, filings, counters)
        sufficiency = self._sufficiency(req, items, counters, broadened)
        drops = counters.model()
        if drops.integrity_alarms:
            _log.warning(
                "retrieval integrity alarm index=%s id_mismatch=%d text_hash_mismatch=%d "
                "registry_mismatch=%d out_of_scope=%d",
                manifest.index_id,
                drops.id_mismatch,
                drops.text_hash_mismatch,
                drops.registry_mismatch,
                drops.out_of_scope,
            )
        errors: list[ErrorCode] = []
        if not items:
            errors.append(ErrorCode.RETRIEVAL_EMPTY)
        elif not sufficiency.sufficient:
            errors.append(ErrorCode.RETRIEVAL_INSUFFICIENT)
        result = RetrievalResult(
            request_hash=request_hash,
            index_id=manifest.index_id,
            items=items,
            sufficiency=sufficiency,
            diagnostics=RetrievalDiagnostics(
                dense_candidates=attempt.dense_candidates,
                lexical_candidates=attempt.lexical_candidates,
                fused_candidates=attempt.fused_candidates,
                collapsed_duplicates=attempt.collapsed,
                broadened=broadened,
                latency_ms=max(0, int((self._monotonic() - started) * 1000)),
            ),
        )
        return RetrievalOutcome(
            result=result,
            drops=drops,
            errors=errors,
            warnings=[WarningCode.EVIDENCE_BROADENED] if broadened else [],
        )

    # -- index and query vector ---------------------------------------------------------------

    def _resolve_index(self, req: RetrievalRequest) -> tuple[IndexManifestRecord, DenseConfig]:
        record = (
            self._indexes.get_index(req.index_id)
            if req.index_id is not None
            else self._indexes.serving_index()
        )
        if record.status is not IndexStatus.ready:
            raise _not_ready("index_not_ready", "The index is not ready.", index_id=record.index_id)
        return record, self._indexes.dense_config(record.index_id)

    def _query_vector(self, text: str, manifest: IndexManifestRecord) -> tuple[float, ...]:
        key = (sha256_hex(text), manifest.embedding_model_id)
        with self._cache_lock:
            cached = self._cache.get(key)
            if cached is not None:
                self._cache.move_to_end(key)
                return cached
        result = self._embedder.embed([text], purpose="embedding_query")
        if result.model_id != manifest.embedding_model_id:
            raise IndexingError(
                ErrorCode.EMBED_FAILED,
                retryable=False,
                user_message="The query embedding model differs from the index model.",
                details={"failure": "embedding_model_mismatch"},
            )
        vector = result.vectors[0] if result.vectors else ()
        if result.dimension != manifest.embedding_dim or len(vector) != manifest.embedding_dim:
            raise IndexingError(
                ErrorCode.EMBED_DIM_MISMATCH,
                retryable=False,
                user_message="The query embedding dimension differs from the index.",
                details={"failure": "dimension_mismatch"},
            )
        if self._config.query_cache_size:
            with self._cache_lock:
                self._cache[key] = vector
                while len(self._cache) > self._config.query_cache_size:
                    self._cache.popitem(last=False)
        return vector

    @staticmethod
    def _bm25(manifest: IndexManifestRecord) -> Bm25Params:
        config = manifest.lexical_config
        k, b = config.get("k"), config.get("b")
        if k is None and b is None:
            return DEFAULT_BM25
        error: IndexingError | None = None
        params = DEFAULT_BM25
        try:
            params = Bm25Params(
                k=float(k) if isinstance(k, int | float) else DEFAULT_BM25.k,
                b=float(b) if isinstance(b, int | float) else DEFAULT_BM25.b,
            )
        except ValueError:
            error = _not_ready(
                "lexical_config_invalid", "The index lexical configuration is invalid."
            )
        if error is not None:
            raise error
        return params

    # -- one attempt --------------------------------------------------------------------------

    def _query(
        self,
        req: RetrievalRequest,
        manifest: IndexManifestRecord,
        dense: DenseConfig,
        vector: tuple[float, ...] | None,
    ) -> tuple[QueryOutcome, QueryOutcome]:
        collection = manifest.qdrant_collection
        dense_out = lexical_out = QueryOutcome.empty()
        if req.mode in ("hybrid", "dense"):
            assert vector is not None
            if dense.layout is DenseLayout.multivector_maxsim:
                dense_out = self._store.query_dense_multivector(
                    collection, [list(vector)], req.filters, req.dense_k
                )
            else:
                dense_out = self._store.query_dense(
                    collection, list(vector), req.filters, req.dense_k
                )
        if req.mode in ("hybrid", "lexical"):
            lexical_out = self._store.query_lexical(
                collection,
                LexicalQuery(text=req.query_text),
                req.filters,
                req.lexical_k,
                bm25=self._bm25(manifest),
            )
        return dense_out, lexical_out

    @staticmethod
    def _intact(points: Sequence[ScoredPoint], counters: _Counters) -> list[ScoredPoint]:
        kept = []
        for point in points:
            if sha256_hex(point.payload.text) != point.payload.text_sha256:
                counters.add("text_hash_mismatch")
                continue
            kept.append(point)
        return kept

    def _filing(self, filing_id: UUID, cache: dict[UUID, Filing | None]) -> Filing | None:
        if filing_id not in cache:
            found: Filing | None = None
            error: CIIError | None = None
            try:
                found = self._filings.get_filing(filing_id)
            except CIIError as exc:
                if exc.code is not ErrorCode.STORE_NOT_FOUND:
                    error = exc
            if error is not None:
                raise error  # an unavailable registry is an outage, not "no evidence"
            cache[filing_id] = found
        return cache[filing_id]

    def _consistent(
        self,
        payload: PayloadV1,
        scope: Sequence[UUID],
        cache: dict[UUID, Filing | None],
        counters: _Counters,
    ) -> bool:
        if not any(issuer in payload.issuer_ids for issuer in scope):
            counters.add("out_of_scope")
            return False
        filing = self._filing(payload.filing_id, cache)
        if (
            filing is None
            or filing.accession_number != payload.accession_number
            or filing.form != payload.form
            or yyyymmdd(filing.filing_date) != payload.filing_date_int
            or filing.archive_cik != payload.archive_cik
            or filing.sec_filing_index_url != payload.sec_filing_index_url
        ):
            counters.add("registry_mismatch")
            return False
        return True

    def _relevant(self, query: str, hit: FusedHit) -> bool:
        config = self._config
        if lexical_coverage(query, hit.payload.lexical_text) >= config.lexical_coverage_min:
            return True
        return (
            config.relevance_tau is not None
            and hit.dense_score is not None
            and hit.dense_score >= config.relevance_tau
        )

    def _attempt(
        self,
        req: RetrievalRequest,
        manifest: IndexManifestRecord,
        dense: DenseConfig,
        vector: tuple[float, ...] | None,
        counters: _Counters,
        filings: dict[UUID, Filing | None],
    ) -> _Attempt:
        dense_out, lexical_out = self._query(req, manifest, dense, vector)
        counters.store(dense_out.dropped)
        counters.store(lexical_out.dropped)
        dense_ranked: list[RankedHit] = roll_up(
            self._intact(dense_out.points, counters), aggregate=self._config.aggregate
        )
        lexical_ranked = roll_up(self._intact(lexical_out.points, counters))
        fused = rrf_fuse(dense_ranked, lexical_ranked, k=req.rrf_k)
        scope = req.filters.issuer_ids
        checked = [hit for hit in fused if self._consistent(hit.payload, scope, filings, counters)]
        collapsed = 0
        if req.collapse_duplicates:
            filters = req.filters
            period_filter = (
                filters.report_period_from is not None
                or filters.report_period_to is not None
                or filters.fiscal_years is not None
            )
            checked, collapsed = collapse_duplicates(checked, period_filter=period_filter)
        relevant = [hit for hit in checked if self._relevant(req.query_text, hit)]
        counters.add("irrelevant", len(checked) - len(relevant))
        final = select_final(
            relevant, scope=scope, per_issuer_min=req.per_issuer_min, final_k=req.final_k
        )
        return _Attempt(
            final=final,
            dense_candidates=len(dense_ranked),
            lexical_candidates=len(lexical_ranked),
            fused_candidates=len(fused),
            collapsed=collapsed,
            sufficiency=self._coverage(scope, final),
        )

    @staticmethod
    def _coverage(scope: Sequence[UUID], final: Sequence[FusedHit]) -> EvidenceSufficiency:
        per_issuer = {
            issuer: any(issuer in hit.payload.issuer_ids for hit in final) for issuer in scope
        }
        return EvidenceSufficiency(
            sufficient=bool(final) and all(per_issuer.values()), per_issuer=per_issuer, reasons=[]
        )

    def _broaden(self, req: RetrievalRequest) -> RetrievalRequest:
        window = self._config.corpus_window
        filters = RetrievalFilters.model_validate(
            req.filters.model_dump()
            | {
                "section_codes": None,
                "filing_date_from": window[0] if window else None,
                "filing_date_to": window[1] if window else None,
            }
        )
        return RetrievalRequest.model_validate(
            req.model_dump()
            | {
                "filters": filters,
                "dense_k": min(MAX_K, req.dense_k * 2),
                "lexical_k": min(MAX_K, req.lexical_k * 2),
            }
        )

    # -- result items -------------------------------------------------------------------------

    def _issuer_refs(
        self, payload: PayloadV1, filing: Filing, counters: _Counters
    ) -> dict[UUID, IssuerRef]:
        header_names = {filer.cik: filer.conformed_name for filer in filing.header_filers}
        refs: dict[UUID, IssuerRef] = {}
        missing: list[tuple[UUID, str]] = []
        for issuer_id, cik in zip(payload.issuer_ids, payload.ciks, strict=True):
            name = header_names.get(cik)
            if name:
                refs[issuer_id] = IssuerRef(issuer_id=issuer_id, cik=cik, name=name)
            else:
                missing.append((issuer_id, cik))
        found = (
            self._directory.refs([issuer for issuer, _ in missing])
            if (missing and self._directory is not None)
            else {}
        )
        for issuer_id, cik in missing:
            ref = found.get(issuer_id)
            if ref is not None and ref.cik == cik:
                refs[issuer_id] = ref
            else:
                counters.add("issuer_name_fallback")
                refs[issuer_id] = IssuerRef(issuer_id=issuer_id, cik=cik, name=f"CIK {cik}")
        return refs

    def _items(
        self,
        req: RetrievalRequest,
        index_id: str,
        final: Sequence[FusedHit],
        filings: dict[UUID, Filing | None],
        counters: _Counters,
    ) -> list[RetrievedChunk]:
        items: list[RetrievedChunk] = []
        scope = req.filters.issuer_ids
        for rank, hit in enumerate(final, start=1):
            payload = hit.payload
            filing = filings.get(payload.filing_id)
            assert filing is not None  # checked in _consistent
            refs = self._issuer_refs(payload, filing, counters)
            attributed = next(issuer for issuer in scope if issuer in payload.issuer_ids)
            co_issuers = [refs[issuer] for issuer in payload.issuer_ids if issuer != attributed]
            items.append(
                RetrievedChunk(
                    chunk_id=payload.chunk_id,
                    point_id=payload.chunk_id,
                    index_id=index_id,
                    text=payload.text,
                    text_sha256=payload.text_sha256,
                    issuer=refs[attributed],
                    co_issuers=co_issuers,
                    filing=FilingRef(
                        filing_id=filing.filing_id,
                        accession_number=filing.accession_number,
                        form=filing.form,
                        filing_date=filing.filing_date,
                        report_date=filing.report_date,
                        archive_cik=filing.archive_cik,
                        sec_primary_document_url=filing.sec_primary_document_url,
                        sec_filing_index_url=filing.sec_filing_index_url,
                        joint_filers=co_issuers,
                    ),
                    form_family=payload.form_family,
                    report_period_end=(
                        date_from_yyyymmdd(payload.report_period_end_int)
                        if payload.report_period_end_int is not None
                        else None
                    ),
                    fiscal_year=payload.fiscal_year,
                    section_code=payload.section_code,
                    section_title=payload.locator.section_title,
                    content_type=payload.content_type,
                    locator=payload.locator,
                    scores=RetrievalScores(
                        dense_rank=hit.dense_rank,
                        dense_score=hit.dense_score,
                        lexical_rank=hit.lexical_rank,
                        lexical_score=hit.lexical_score,
                        rrf_score=hit.rrf_score,
                        final_rank=rank,
                    ),
                    injection_risk="none",  # not assessed here; EvidenceSanitizer sets it (K §5)
                )
            )
            if self._url_index is not None:
                self._url_index.record(payload.chunk_id, payload.sec_document_url)
        return items

    @staticmethod
    def _sufficiency(
        req: RetrievalRequest,
        items: Sequence[RetrievedChunk],
        counters: _Counters,
        broadened: bool,
    ) -> EvidenceSufficiency:
        scope = req.filters.issuer_ids
        per_issuer = {
            issuer: any(
                item.issuer.issuer_id == issuer
                or any(co.issuer_id == issuer for co in item.co_issuers)
                for item in items
            )
            for issuer in scope
        }
        reasons: list[str] = []
        if not items:
            reasons.append(ErrorCode.RETRIEVAL_EMPTY.value)
        reasons.extend(
            f"issuer_not_covered:{issuer}" for issuer, ok in per_issuer.items() if not ok
        )
        irrelevant = counters.values.get("irrelevant", 0)
        if irrelevant:
            reasons.append(f"irrelevant_dropped:{irrelevant}")
        sufficient = bool(items) and all(per_issuer.values())
        if items and not sufficient:
            reasons.append(ErrorCode.RETRIEVAL_INSUFFICIENT.value)
        if broadened:
            reasons.append(WarningCode.EVIDENCE_BROADENED.value)
        return EvidenceSufficiency(sufficient=sufficient, per_issuer=per_issuer, reasons=reasons)


__all__ = ["MAX_K", "HybridRetrieverImpl", "RetrievalConfig"]
