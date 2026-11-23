# F — Module Responsibilities and Interface Contracts

**Status:** PROPOSED. Python 3.12, Pydantic v2. Code blocks are **normative interface specifications**: names, fields, types and constraints are binding once approved; bodies are intentionally absent.

**Golden rule for parallel implementation:** every identifier, enum and data shape that crosses a module boundary lives in `cii/contracts/` and nowhere else. Modules talk to each other only through the public service interfaces in §2 and the ports in §3.

**Package 0.9.3:** C-05 `LateNoticeAssessment` v3 keeps notice presence, the two representations, evidence completeness, the report filing outcome and the final `LateNoticeOutcome` as separate fields; C-06 `RepresentationCheck` v3 and `Part2Evidence`; C-07 `ArchiveCandidatePlan`, `ArchiveProbe.ordinal`/`transient`, `archive_candidates` as a pure function; C-08 `FreezeSpec`/`EvalRunSpec` pinned versions and resolved `case_ids`, `EvaluationRunner` relies on the database guards (E §3.14) and maps `CIE0x` SQLSTATEs to `EVAL_*` codes.
**Package 0.9.2:** C-06 RepresentationCheck contract and per-representation validation in LateNoticeAssessment/LateFilingNoticeRecord; C-07 deterministic archive-CIK candidate ordering contract; C-08 EvaluationRunner enforcement boundary documented.
**Package 0.9.1:** archive-CIK resolution and header filers (R2-02: §2.2–2.4, §4.3), late-filing-notice assessment (R2-05: §2.1, §4.4), verified vs retrieval-ready counts (R2-03: §2.4, §2.7, §4.3a), evaluation freeze (R2-01: §2.9, §4.9), co-registrant retrieval attribution (R2-02: §4.7).

---

## 1. Module map

| # | Module | Owns tables (sole writer) | Public interface (§2) | May depend on | Must never |
|---|---|---|---|---|---|
| 1 | `cii.catalogue` | `ref_edgar_location_code`, `discovery_run`, `issuer`, `issuer_alias`, `issuer_ticker_observation`, `issuer_sic_observation`, `issuer_eligibility_decision`, `issuer_relationship`, `availability_run`, `late_filing_notice` | `DiscoveryService`, `EligibilityService`, `AvailabilityService`, `CatalogueQuery` | sec, registry, xbrl (coverage), ingestion (download test, NT documents), platform (business calendar) | call an LLM to decide eligibility; delete issuers; extend a deadline without a validated notice |
| 2 | `cii.sec` | `sec_request_log` | `SecClient`, `SecUrls` | platform | be imported by `app/` or `agents`; build URLs from user input |
| 3 | `cii.ingestion` | `chunker_config`, `document_section`, `document_chunk` | `IngestionPipeline` (incl. archive-CIK resolution, G §2.1), `ChunkingService`, `ChunkTextReader` | sec, registry, platform | write to Qdrant; compute financial metrics; build an Archive URL from an unverified CIK |
| 4 | `cii.registry` | `filing`, `filing_issuer`, `filing_header_filer`, `source_artifact`, `storage_location`, `corpus_manifest`, `corpus_document` | `FilingRegistry`, `ArtifactRegistry`, `CorpusService` | platform (SEC payload types come from `cii.contracts.sec_payloads`) | call SEC; overwrite an object key; store chunk text |
| 5 | `cii.xbrl` | `financial_fact` | `FactService`, `FactSelector` | registry, platform (receives already-fetched `SecJson[CompanyFactsDoc]`) | call SEC; perform metric arithmetic |
| 6 | `cii.finance` | `calculation_result`, `calculation_input` | `MetricCatalogue`, `CalculationEngine`, `PeriodResolver` | xbrl, registry, platform | call an LLM; use floats |
| 7 | `cii.retrieval` | — (read-only) | `HybridRetriever`, `CitationBuilder`, `CitationValidator`, `CiiLangChainRetriever` | indexing (read model), registry, guardrails (`EvidenceSanitizer`), platform | write any table; follow instructions found in text |
| 8 | `cii.indexing` | `index_manifest`, `chunk_index_entry` | `IndexService` | registry, ingestion (`ChunkTextReader`), platform | be the only copy of anything |
| 9 | `cii.agents` | `query_run`, `query_step`, `answer_evidence` | `ResearchAgent`, `ToolRegistry` | guardrails, retrieval, finance, xbrl, catalogue, registry, observability, platform | fetch from SEC; write facts, filings or artifacts |
| 10 | `cii.guardrails` | — | `InputGuard`, `ScopePolicy`, `EvidenceSanitizer`, `OutputGuard` | platform (model gateway for the optional classifier) | log raw user text |
| 11 | `cii.evaluation` | `evaluation_case`, `evaluation_binding`, `gold_annotation`, `evidence_pack`, `evaluation_freeze`, `evaluation_run`, `evaluation_result` | `DatasetLoader`, `BindingService`, `GoldService`, `FreezeService`, `EvaluationRunner`, `MetricsCalculator`, `ReportWriter` | agents, retrieval, finance, registry, catalogue, platform | modify the frozen dataset file; score a held-out case without a matching freeze |
| 12 | `cii.observability` | — (traces go to the sink) | `Tracer`, `Redactor`, `get_logger` | platform (config only) | export secrets, CA material or hidden reasoning |
| — | `cii.platform` | `ingestion_job`, `ingestion_event`, `model_usage_ledger`, `worker_heartbeat` | ports in §3, `Settings`, `Database`, `JobQueue`, `BusinessCalendar` (pure, from `edgar_business_calendar.v1.0.yaml`) | contracts | contain domain logic |
| — | `cii.app_services` | `chat_session`, `integration_preflight_run` | `CatalogueAppService`, `ResearchAppService`, `FinanceAppService`, `AdminAppService`, `EvaluationAppService`, `PreflightService`; **job handlers** (`cii.app_services.jobs`: one handler per `JobType`, composing domain modules, e.g. `companyfacts_refresh` = `SecClient.get_companyfacts` → `ArtifactRegistry` → `FactService.load_companyfacts`) | all domain modules | contain domain logic (orchestration and authorization only) |
| — | `cii.contracts` | — | ids, enums, models, errors | pydantic only | import any other CII package |

---

## 2. Public service interfaces (per module)

All methods are synchronous (the worker and Streamlit are synchronous; concurrency inside a method is an implementation detail). All raise only `CIIError` subclasses (§6). Interfaces are `typing.Protocol` classes in `cii/<module>/api.py`.

### 2.1 `cii.catalogue`

```python
class DiscoveryService(Protocol):
    def run_discovery(self, source: DiscoverySource, *, dry_run: bool = False) -> DiscoveryRunSummary: ...
    def refresh_issuer(self, cik: CIK, *, history_since: date | None = None) -> IssuerSnapshot: ...
        # submissions API path; with history_since also fetches the filings.files[] pages covering that date
        # and upserts the filing registry (used by corpus planning — the registry itself never calls SEC)
    def nominate(self, cik: CIK, rationale: str, reviewer: str) -> IssuerSnapshot: ...

class EligibilityService(Protocol):
    def evaluate(self, issuer_id: UUID, *, rules_version: str | None = None) -> EligibilityDecision | None: ...
    def record_manual_decision(self, cmd: ManualDecisionCommand) -> EligibilityDecision: ...
    def export_review_queue(self, out_path: Path, *, include_spot_check: bool = True) -> int: ...
    def import_reviews(self, csv_path: Path, reviewer: str) -> ReviewImportSummary: ...  # one transaction

class AvailabilityService(Protocol):
    def evaluate(self, issuer_id: UUID, *, check_time: datetime | None = None,
                 download_test: bool = True) -> AvailabilityResult: ...
    def refresh_batch(self, scope: AvailabilityScope) -> AvailabilityBatchSummary: ...
    def assess_late_notice(self, nt_filing_id: UUID) -> LateFilingNoticeRecord: ...
        # fetches header + primary document through IngestionPipeline.fetch_primary, runs the Part II parser v3 (G §5.3.1);
        # stores evidence only — the LateNoticeOutcome is computed per availability run (assess inside ExpectedCoverage)
    def export_nt_review_queue(self, out_path: Path) -> int: ...   # outcomes evidence_undetermined, evidence_contradictory, period_unknown
    def import_nt_reviews(self, csv_path: Path, reviewer: str) -> ReviewImportSummary: ...   # manual_both_made | manual_not_both_made + rationale

class CatalogueQuery(Protocol):                       # read side used by UI and tools
    def search(self, q: CatalogueSearch) -> Page[CatalogueEntry]: ...
    def get_profile(self, ref: UUID | CIK) -> IssuerProfile: ...
    def resolve_mentions(self, text: str, within: list[UUID]) -> list[IssuerMention]: ...   # deterministic alias matching
```

### 2.2 `cii.sec`

```python
class SecClient(Protocol):
    def get_submissions(self, cik: CIK, *, max_age: timedelta | None = None) -> SecJson[SubmissionsDoc]: ...
    def get_submissions_page(self, file_name: str) -> SecJson[SubmissionsPage]: ...     # names from filings.files[]
    def get_companyfacts(self, cik: CIK, *, max_age: timedelta | None = None) -> SecJson[CompanyFactsDoc]: ...
    def get_companyconcept(self, cik: CIK, taxonomy: str, tag: str) -> SecJson[CompanyConceptDoc]: ...
    def get_filing_document_list(self, cik: CIK, accession: Accession) -> SecParsed[FilingDocumentList]: ...
        # GET {accession}-index-headers.html: SGML header (filers, SIC at filing, period, dates, 8-K item text)
        # and one <DOCUMENT> block per file with TYPE, SEQUENCE, FILENAME, DESCRIPTION (observed, E-29).
        # cik = the archive candidate being probed (G §2.1) or the verified filing.archive_cik; never assumed.
    def get_filing_index(self, cik: CIK, accession: Accession) -> SecJson[FilingDirectoryIndex]: ...
        # optional: index.json lists file names, sizes, last-modified (no SEC document types); cik = archive_cik
    def download_document(self, cik: CIK, accession: Accession, document_name: DocumentName,
                          *, max_bytes: int) -> SecDownload: ...
        # cik = filing.archive_cik; callers pass Filing.archive_cik only when archive_cik_status == verified
    def download_bulk_submissions(self, dest_dir: Path) -> SecDownload: ...

class SecUrls(Protocol):                              # pure functions, the only URL builder
    def submissions(self, cik: CIK) -> SecUrl: ...
    def companyfacts(self, cik: CIK) -> SecUrl: ...
    def filing_directory(self, cik: CIK, accession: Accession) -> ArchiveUrl: ...
    def filing_index_headers(self, cik: CIK, accession: Accession) -> ArchiveUrl: ...  # '{accession}-index-headers.html'
    def filing_index_json(self, cik: CIK, accession: Accession) -> ArchiveUrl: ...
    def filing_index_page(self, cik: CIK, accession: Accession) -> ArchiveUrl: ...
        # '…/{cik_int}/{accession_nodash}/{accession}-index.html' (human page inside the accession directory, cited)
    def document(self, cik: CIK, accession: Accession, document_name: DocumentName) -> ArchiveUrl: ...

# The payload models below live in cii/contracts/sec_payloads.py (shared kernel), so registry, xbrl and
# catalogue can type their signatures without importing cii.sec.
class SecJson(ContractModel, Generic[T]):
    download: SecDownload                  # every response is streamed to a staging file (registrable as an original)
    from_cache: bool
    snapshot_artifact_id: UUID | None      # set when the caller registers the snapshot
    parsed: T

class SecDownload(ContractModel):
    url: SecUrl; http_status: int; retrieved_at: datetime; etag: str | None; last_modified: str | None
    content_type: str | None; byte_size: int; sha256: Sha256; staging_path: Path

class SecParsed(ContractModel, Generic[T]):           # a downloaded non-JSON SEC resource plus its parse
    download: SecDownload; parsed: T

class FilingDocument(ContractModel):
    sequence: int; sec_document_type: str; file_name: DocumentName; description: str | None

class HeaderFiler(ContractModel):                     # one FILER section of the SGML header (E-29, E-31)
    ordinal: int = Field(ge=1); cik: CIK; conformed_name: str; sic: SIC | None
    state_of_incorporation: str | None; fiscal_year_end_mmdd: str | None
    form_type: str | None; file_number: str | None; film_number: str | None

class FilingDocumentList(ContractModel):
    accession_number: Accession; submission_type: str; period_of_report: date | None
    filed_as_of_date: date; date_as_of_change: date | None
    filers: list[HeaderFiler] = Field(min_length=1)   # every FILER section, in header order
    item_information: list[str]                       # 8-K item descriptions when present
    documents: list[FilingDocument]
```

`SubmissionsDoc`, `CompanyFactsDoc`, `FilingDirectoryIndex` and `FilingDocumentList` are Pydantic models with `extra="allow"` (SEC may add fields) and required fields per the observed schemas (validation report E-16 submissions; E-03/E-04/E-17 XBRL APIs; E-29 index and header pages). A schema-snapshot test fails loudly if a required field disappears.

### 2.3 `cii.ingestion`

```python
class IngestionPipeline(Protocol):
    def resolve_archive_cik(self, filing_id: UUID) -> ArchiveCikResolution: ...
        # G §2.1: probes candidates in order, accepts only header evidence; idempotent (returns the stored result
        # when archive_cik_status == verified); persists via FilingRegistry.record_archive_resolution
    def ingest_filing(self, filing_id: UUID, *, options: IngestOptions = IngestOptions()) -> IngestOutcome: ...
        # first step of the fetch stage = resolve_archive_cik; documents are downloaded only from archive_cik
    def fetch_and_smoke_test(self, filing_id: UUID) -> DownloadTest: ...      # used by availability
    def fetch_primary(self, filing_id: UUID) -> PrimaryDocumentRef: ...       # header + primary only, normalized (NT notices)
    def reparse(self, filing_id: UUID, *, parser_version: str) -> IngestOutcome: ...

class ChunkingService(Protocol):
    def chunk_filing(self, filing_id: UUID, chunker_id: str) -> ChunkSetSummary: ...

class ChunkTextReader(Protocol):
    def read(self, chunk_ids: Sequence[UUID]) -> list[ChunkText]: ...         # from chunk_set artifacts

class IngestOptions(ContractModel):
    chunker_ids: list[str] = ["c1_fixed_window_v1", "c2_section_recursive_v1", "c3_section_paragraph_table_v1"]
    exhibit_type_patterns: list[str] = [r"^EX-99(\.[0-9]+)?$", r"^EX-13$"]   # applied with the rules in G §7.2 / corpus_selection spec
    force_refetch: bool = False
```

### 2.4 `cii.registry`

```python
class FilingRegistry(Protocol):
    def upsert_filings_from_submissions(self, issuer_id: UUID, cik: CIK, doc: SubmissionsDoc,
                                        snapshot_artifact_id: UUID, *, tracked_forms: set[str]) -> FilingUpsertSummary: ...
    def get_filing(self, ref: UUID | Accession) -> Filing: ...
    def list_filings(self, q: FilingQuery) -> list[Filing]: ...
    def set_stage_status(self, filing_id: UUID, stage: PipelineStage, status: StageStatus,
                         *, error: CIIError | None = None, versions: ProcessingVersions | None = None) -> None: ...
    def archive_candidates(self, filing_id: UUID) -> ArchiveCandidatePlan: ...   # G §2.1, rule archive_candidates@2.0.0 (C-07):
        # reads the SET of linked CIKs, then orders in the application — submitter if linked, other linked CIKs by INTEGER value,
        # submitter last if unlinked (unless known non-filer); invalid/duplicate values excluded with reasons. Pure function of
        # (submitter, set of links, non-filer flag): database row order, padding and duplicates cannot change the result.
    def record_archive_resolution(self, filing_id: UUID, res: ArchiveCikResolution,
                                  header: FilingDocumentList | None) -> Filing: ...
        # one transaction: archive columns + URLs (built by SecUrls from archive_cik), filing_header_filer rows,
        # filing_issuer.evidence/header_filer_ordinal, submitter_is_filer; CHECKs ck_archive_* enforce consistency

class ArtifactRegistry(Protocol):
    def register_original(self, dl: SecDownload, *, artifact_type: ArtifactType, filing_id: UUID | None,
                          issuer_id: UUID | None, document_name: str | None,
                          sec_document_type: str | None) -> SourceArtifact: ...          # idempotent
    def register_original_bytes(self, content: bytes, *, provenance: HttpProvenance, artifact_type: ArtifactType,
                                issuer_id: UUID | None, document_name: str) -> SourceArtifact: ...
        # for originals extracted from a downloaded container (bulk ZIP entries): provenance = the container's
        # HTTP metadata, document_name = entry name; identity = (container URL, sha256 of the entry bytes)
    def register_derived(self, src: Path | bytes, *, artifact_type: ArtifactType, derived_from: UUID | None,
                         producer: ProducerProvenance, mime_type: str) -> SourceArtifact: ...  # idempotent
    def open_bytes(self, artifact_id: UUID, *, verify: bool = False) -> BinaryIO: ...    # decompressed original bytes
    def verify(self, artifact_id: UUID) -> ArtifactVerification: ...
    def lineage(self, filing_id: UUID) -> FilingLineage: ...

class CorpusService(Protocol):
    def plan(self, rules: CorpusSelectionRules, *, header_lists: Mapping[Accession, FilingDocumentList] | None = None
             ) -> CorpusPlan: ...                                         # reads the filing registry only (history loaded
                                                                          # beforehand by DiscoveryService.refresh_issuer(history_since));
                                                                          # header_lists refine level-2 dedupe (G §6.2)
    def create_manifest(self, plan: CorpusPlan, *, name: str, version: str) -> UUID: ...
    def recount(self, corpus_manifest_id: UUID) -> CorpusCounts: ...       # G §6.3 verified counting; no index involved
    def freeze(self, corpus_manifest_id: UUID, *, frozen_by: str) -> CorpusManifestRecord: ...
        # preconditions: archive CIKs verified, terminal stage statuses; never requires an index (M5)
```

### 2.5 `cii.xbrl`

```python
class FactService(Protocol):
    def load_companyfacts(self, issuer_id: UUID, doc: SecJson[CompanyFactsDoc],
                          projection: ConceptProjection) -> FactLoadSummary: ...
    def coverage(self, doc: CompanyFactsDoc, groups: ConceptGroups, period: FiscalPeriodRef) -> list[ConceptCoverage]: ...
    def query(self, q: FactQuery) -> list[FinancialFact]: ...

class FactSelector(Protocol):
    def select(self, req: FactSelectionRequest) -> FactSelection: ...
```

### 2.6 `cii.finance`

```python
class MetricCatalogue(Protocol):
    def get(self, metric_id: str) -> MetricDefinition: ...
    def list(self) -> list[MetricDefinition]: ...

class PeriodResolver(Protocol):
    def resolve(self, issuer_id: UUID, spec: PeriodSpec) -> ResolvedPeriod: ...

class CalculationEngine(Protocol):
    def calculate(self, req: CalculationRequest) -> CalculationResult: ...
    def compare(self, req: ComparisonRequest) -> ComparisonResult: ...
```

### 2.7 `cii.indexing`

```python
class IndexService(Protocol):
    def create_index(self, spec: IndexSpec) -> IndexManifestRecord: ...       # creates collection + payload indexes
    def build(self, index_id: IndexId, scope: IndexScope) -> IndexBuildSummary: ...   # embed + upsert, resumable
    def verify(self, index_id: IndexId) -> IndexVerification: ...
        # point/chunk counts, payload sample, and corpus retrieval readiness (G §6.5) written to index_manifest
    def activate(self, index_id: IndexId) -> None: ...                         # atomically switch serving index
    def refresh_payload_issuers(self, filing_ids: Sequence[UUID]) -> int: ...  # set_payload issuer_ids/ciks after filing_issuer changes
    def retire(self, index_id: IndexId, *, drop_collection: bool) -> None: ...
    def serving_index(self) -> IndexManifestRecord: ...
```

### 2.8 `cii.retrieval`

```python
class HybridRetriever(Protocol):
    def retrieve(self, req: RetrievalRequest) -> RetrievalResult: ...

class CitationBuilder(Protocol):
    def build(self, draft: DraftAnswer, evidence: list[EvidenceItem]) -> list[CandidateCitation]: ...

class CitationValidator(Protocol):
    def validate(self, draft: DraftAnswer, candidates: list[CandidateCitation],
                 evidence: list[EvidenceItem], calculations: list[CalculationResult],
                 scope_issuer_ids: list[UUID]) -> CitationReport: ...

class CiiLangChainRetriever(BaseRetriever):       # langchain_core adapter over HybridRetriever
    retriever: HybridRetriever; default_filters: RetrievalFilters
    # _get_relevant_documents returns langchain_core Document(page_content=text, metadata=RetrievedChunk dict)
```

### 2.9 `cii.agents`, `cii.guardrails`, `cii.evaluation`, `cii.observability`

```python
class ResearchAgent(Protocol):
    def run(self, req: ResearchRequest) -> AnswerEnvelope: ...

class InputGuard(Protocol):
    def check(self, text: str) -> InputCheck: ...                     # normalized text, PII findings, injection signals
class ScopePolicy(Protocol):
    def decide(self, text: str, ctx: PolicyContext) -> PolicyResult: ...
class EvidenceSanitizer(Protocol):
    def sanitize(self, items: list[EvidenceItem]) -> list[EvidenceItem]: ...   # neutralizes instructions, sets injection_risk
class OutputGuard(Protocol):
    def check(self, draft: DraftAnswer, ctx: OutputContext) -> OutputCheck: ...

class FreezeService(Protocol):                                       # R2-01, L §3.4; database-enforced in 0.9.3 (C-08, E §3.14)
    def freeze(self, spec: FreezeSpec) -> EvaluationFreezeRecord: ...
        # insert-only (trg_eval_freeze_guard); the database requires the named binding/gold versions to be completely frozen
        # and dev_run_ids to be dev-only runs, and computes case/binding/gold digests and frozen_at itself
    def get(self, freeze_id: UUID) -> EvaluationFreezeRecord: ...

class EvaluationRunner(Protocol):
    def run(self, spec: EvalRunSpec) -> EvalRunSummary: ...
        # Connects as cii_eval (the only role with write privileges on evaluation tables). Resolves the selection into
        # evaluation_run.case_ids for EVERY case_selection and writes the run's frozen fields; the database guard
        # (trg_eval_run_guard, E §3.14) then enforces, for every role and write path: EVAL_HELDOUT_LOCKED (CIE01) when any
        # selected case is held-out without freeze_id; EVAL_FREEZE_MISMATCH (CIE02) when the freeze kind, frozen fields,
        # column-backed frozen values or versions differ; EVAL_FREEZE_TAMPERED (CIE05) when frozen data changed since the
        # freeze. The runner pre-checks the same rules to fail fast and still checks sha256(frozen fields) == config_hash;
        # neither pre-check is a security boundary (0.9.2's "application-level only" statement is withdrawn, C-08).
        # Every CIE0x error is non-retryable: the eval_run job fails without retry.

class Tracer(Protocol):
    def start_run(self, *, run_id: UUID, name: str, attributes: TraceAttributes) -> TraceHandle: ...
    def span(self, name: str, *, attributes: Mapping[str, JsonScalar]) -> ContextManager[SpanHandle]: ...
    def generation(self, rec: GenerationRecord) -> None: ...          # redacted before this call
    def event(self, name: str, *, attributes: Mapping[str, JsonScalar]) -> None: ...
    def score(self, run_id: UUID, name: str, value: float, comment: str | None = None) -> None: ...
    def flush(self) -> None: ...

class Redactor(Protocol):
    def redact(self, value: Any) -> Any: ...                          # recursive; strings, dicts, lists, models
```

### 2.10 `cii.app_services` (the only API used by `app/` and `cii.cli`)

```python
class CatalogueAppService(Protocol):
    def search(self, q: CatalogueSearch) -> Page[CatalogueEntry]: ...
    def profile(self, issuer_id: UUID) -> IssuerProfile: ...
    def request_refresh(self, issuer_id: UUID, *, requested_by: str) -> JobRef: ...   # enqueues, never calls SEC

class ResearchAppService(Protocol):
    def open_session(self, user_ref: str) -> SessionState: ...
    def update_selection(self, session_id: UUID, issuer_ids: list[UUID], filters: QueryFilters) -> SessionState: ...
    def ask(self, session_id: UUID, text: str) -> AnswerEnvelope: ...

class FinanceAppService(Protocol):
    def calculate(self, req: CalculationRequest) -> CalculationResult: ...
    def compare(self, req: ComparisonRequest) -> ComparisonResult: ...

class AdminAppService(Protocol):
    def job_status(self, job_ids: list[UUID] | None = None) -> list[JobStatusView]: ...
    def usage_summary(self, days: int = 7) -> UsageSummary: ...
    def preflight_report(self) -> PreflightReport | None: ...
```

---

## 3. Ports (platform adapters)

```python
class ObjectStore(Protocol):
    def put(self, key: str, src: BinaryIO, *, content_type: str, codec: StorageCodec) -> PutResult: ...
        # idempotent: if head(key) exists with the same stored size → no-op, returns existed=True
    def get(self, key: str) -> BinaryIO: ...              # stored bytes (compressed if codec = gzip)
    def head(self, key: str) -> ObjectMeta | None: ...
    def delete(self, key: str) -> None: ...
    def iter_keys(self, prefix: str) -> Iterator[str]: ...
# Adapters: S3ObjectStore (boto3; endpoint_url, region, bucket from settings), LocalObjectStore (root directory).

class ChatModel(Protocol):
    def complete(self, req: ChatRequest) -> ChatResponse: ...
class EmbeddingModel(Protocol):
    def embed(self, req: EmbeddingRequest) -> EmbeddingResponse: ...

class ChatMessage(ContractModel):
    role: Literal["system", "user", "assistant"]; content: str
class ChatRequest(ContractModel):
    purpose: ModelCallPurpose; messages: list[ChatMessage]; max_tokens: int = Field(ge=1, le=4096)
    temperature: float | None = None          # sent only if capability flag says supported
    json_mode: bool = False                   # sent as response_format only if supported
    timeout_s: float = Field(gt=0, le=120)
    query_run_id: UUID | None = None; eval_run_id: UUID | None = None
class ChatResponse(ContractModel):
    text: str                                 # sanitized: reasoning blocks removed
    finish_reason: str | None; model_id: str; latency_ms: int
    usage: TokenUsage                         # endpoint-reported or estimated (flag)
    raw_reasoning_present: bool
class EmbeddingRequest(ContractModel):
    purpose: Literal["embedding_index", "embedding_query", "preflight"]
    inputs: list[str] = Field(min_length=1)   # batch size capped by capability flag
    timeout_s: float = 60
class EmbeddingResponse(ContractModel):
    vectors: list[list[float]]; model_id: str; dimension: int; latency_ms: int; usage: TokenUsage

class VectorStore(Protocol):                  # Qdrant adapter (qdrant-client)
    def server_version(self) -> str: ...
    def ensure_collection(self, spec: CollectionSpec) -> None: ...
    def upsert(self, collection: str, points: Sequence[PointRecord]) -> UpsertResult: ...
    def query_dense(self, collection: str, vector: list[float], filters: RetrievalFilters, limit: int) -> list[ScoredPoint]: ...
    def query_lexical(self, collection: str, query: LexicalQuery, filters: RetrievalFilters, limit: int) -> list[ScoredPoint]: ...
    def delete_points(self, collection: str, point_ids: Sequence[UUID]) -> None: ...
    def count(self, collection: str, filters: RetrievalFilters | None = None) -> int: ...
    def drop_collection(self, collection: str) -> None: ...

class JobQueue(Protocol):
    def enqueue(self, spec: JobSpec) -> JobRef: ...                       # idempotent by idempotency_key
    def lease(self, worker_id: str, *, job_types: set[JobType] | None = None, lease_s: int = 300) -> LeasedJob | None: ...
    def heartbeat(self, job_id: UUID, worker_id: str) -> None: ...
    def complete(self, job_id: UUID, outcome: JobOutcome) -> None: ...    # succeeded | retry(backoff) | failed | dead_letter

class Clock(Protocol):
    def now(self) -> datetime: ...                                         # timezone-aware UTC; fake in tests
```

---

## 4. Shared contracts (`cii/contracts/`)

### 4.1 Base types and identifiers

```python
class ContractModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

CIK          = Annotated[str, StringConstraints(pattern=r"^[0-9]{10}$")]
Accession    = Annotated[str, StringConstraints(pattern=r"^[0-9]{10}-[0-9]{2}-[0-9]{6}$")]
Sha256       = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
SIC          = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}$")]
Ticker       = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9.\-]{1,12}$")]
DocumentName = Annotated[str, StringConstraints(pattern=r"^(xsl[A-Za-z0-9]+/)?[A-Za-z0-9][A-Za-z0-9._\-]{0,199}$")]
IndexId      = Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]+$")]
EvidenceLabel= Annotated[str, StringConstraints(pattern=r"^E[0-9]{1,3}$")]
SecUrl       = Annotated[str, StringConstraints(pattern=r"^https://(www|data)\.sec\.gov/")]
ArchiveUrl   = Annotated[str, StringConstraints(pattern=r"^https://www\.sec\.gov/Archives/edgar/data/")]
StorageUri   = Annotated[str, StringConstraints(pattern=r"^(s3|local)://[^/]+/blobs/sha256/[0-9a-f]{2}/[0-9a-f]{64}(\.gz)?$")]
JsonScalar   = str | int | float | bool | None

CONTRACT_VERSION = "2.0.0"   # package 0.9.3: breaking enum/contract changes (C-05 … C-08) => major bump per §7;
                             # package 0.9.2 changed contracts without a bump (recorded in VALIDATION_REPORT_0.9.3.md §7)
```

All enums are `StrEnum` with exactly the values of conventions §3.

### 4.2 Issuer

```python
class NameAlias(ContractModel):
    alias_type: Literal["current_name", "former_name"]; name: str
    sec_valid_from: date | None; sec_valid_to: date | None
    first_observed_at: datetime; last_observed_at: datetime

class TickerObservation(ContractModel):
    ticker: Ticker; exchange: str | None
    source: Literal["submissions_api", "bulk_submissions_zip", "company_tickers_exchange", "cover_page_xbrl"]
    first_observed_at: datetime; last_observed_at: datetime; is_current: bool

class SicObservation(ContractModel):
    sic: SIC; sic_description: str | None
    source: Literal["submissions_api", "bulk_submissions_zip", "filing_header"]
    first_observed_at: datetime; last_observed_at: datetime; is_current: bool

class EvidenceRef(ContractModel):
    kind: Literal["sic", "keyword", "filing_excerpt", "submissions_snapshot", "reviewer_note", "shared_accession"]
    artifact_id: UUID | None = None; accession_number: Accession | None = None
    section_code: str | None = None; note: str = Field(max_length=500)

class EligibilityDecision(ContractModel):
    decision_id: UUID; issuer_id: UUID
    classification: IndustryClassification; business_category: BusinessCategory
    decision_basis: DecisionBasis; rules_version: str
    rule_trace: list[RuleTraceEntry]; reason_codes: list[str]; evidence: list[EvidenceRef]
    rationale: str | None; decided_by: str; decided_at: datetime; supersedes_decision_id: UUID | None
    # validator: decision_basis == manual ⇒ rationale ≥ 20 chars and ≥ 1 evidence item

class Issuer(ContractModel):
    issuer_id: UUID; cik: CIK; current_name: str
    aliases: list[NameAlias]; tickers: list[TickerObservation]; sic_history: list[SicObservation]
    entity_type: str | None; current_sic: SIC | None; current_sic_description: str | None
    filer_category: str | None; fiscal_year_end_mmdd: str | None
    incorporation_code: str | None; incorporation_jurisdiction: str | None
    incorporation_country: str | None; business_address_country: str | None
    us_domiciled: bool | None; domicile_rule_version: str | None
    sec_reporting_status: SecReportingStatus; last_periodic_filing_date: date | None
    exchange_listing_status: ExchangeListingStatus
    classification: IndustryClassification; business_category: BusinessCategory
    current_decision: EligibilityDecision | None
    discovery_presence: DiscoveryPresence; first_seen_at: datetime; last_seen_at: datetime

class IssuerRef(ContractModel):
    issuer_id: UUID; cik: CIK; name: str

class CatalogueEntry(ContractModel):          # one row of v_catalogue + computed flags
    issuer: IssuerRef; tickers: list[Ticker]; exchanges: list[str]
    classification: IndustryClassification; business_category: BusinessCategory
    us_domiciled: bool | None; incorporation_jurisdiction: str | None; incorporation_country: str | None
    sec_reporting_status: SecReportingStatus; exchange_listing_status: ExchangeListingStatus
    published_tier: PublishedTier | None; data_tier: DataTier | None
    latest_tracked_form: str | None; latest_tracked_filing_date: date | None
    tenk_count: int; tenk_amendment_count: int; tenq_count: int; tenq_amendment_count: int; eightk_selected_count: int
    tenk_filing_dates: list[date]; tenq_filing_dates: list[date]; eightk_filing_dates: list[date]
    xbrl_coverage_ratio: Decimal | None; core_concept_coverage: list[ConceptCoverage]
    last_success_at: datetime | None; last_attempt_status: Literal["succeeded", "failed"] | None; is_stale: bool
    research_readiness: Literal["indexed", "facts_only", "metadata_only"]
    selectable: bool; chat_enabled: bool; calc_enabled: bool
    failure_reasons: list[AvailabilityReason]
```

### 4.3 Filing, artifact, storage location

```python
class StageStatusSet(ContractModel):
    fetch: StageStatus; parse: StageStatus; validate: StageStatus; index: StageStatus

class FilingIssuerLink(ContractModel):
    issuer_id: UUID; cik: CIK; evidence: FilingIssuerEvidence; header_filer_ordinal: int | None

class ArchiveProbe(ContractModel):                  # one candidate probe of G §2.1
    ordinal: int = Field(ge=1); cik: CIK; http_status: int | None
    outcome: Literal["accepted", "not_found", "header_mismatch", "transient"]; at: datetime   # ArchiveProbeOutcome (0.9.3)

class ArchiveCandidate(ContractModel):              # C-07
    ordinal: int = Field(ge=1); cik: CIK
    source: Literal["submitter_linked", "catalogued_link", "submitter_unlinked_probe"]   # ArchiveCandidateSource

class ArchiveCandidatePlan(ContractModel):          # C-07; persisted in filing.archive_candidates
    rule_version: Literal["archive_candidates@2.0.0"]; submitter_cik: CIK | None
    candidates: list[ArchiveCandidate]              # canonical order; ordinals 1..n
    excluded: list[dict[str, str]]                  # {value, reason: invalid_cik | duplicate | known_non_filer_submitter, role}
    selected: ArchiveCandidate | None = None        # set after acceptance; basis = first_accepted_in_canonical_order

class ArchiveCikResolution(ContractModel):
    accession_number: Accession; submitter_cik: CIK
    status: ArchiveCikStatus                        # verified | failed | unresolved (retry pending)
    archive_cik: CIK | None; submitter_is_filer: bool | None
    header_artifact_id: UUID | None; plan: ArchiveCandidatePlan; probes: list[ArchiveProbe]
    error_code: ErrorCode | None                    # SEC_ARCHIVE_PATH_UNRESOLVED (all rejected) or the transient SEC_* code
    # validator: status == verified ⇔ archive_cik and header_artifact_id are set and probes[-1].outcome == accepted;
    # every probe before the accepted one is not_found or header_mismatch; a transient probe is always the last one

class Filing(ContractModel):
    filing_id: UUID; accession_number: Accession
    form: str; form_family: FormFamily; is_amendment: bool
    filing_date: date; report_date: date | None; items: list[str]
    primary_document: DocumentName | None; primary_doc_description: str | None
    is_xbrl: bool | None; is_inline_xbrl: bool | None
    submitter_cik: CIK; submitter_is_filer: bool | None              # accession prefix; may be a filing agent
    archive_cik: CIK | None; archive_cik_status: ArchiveCikStatus    # the only CIK used in Archive URLs
    linked_issuers: list[FilingIssuerLink]; header_filers: list[HeaderFiler]   # header_filers empty until resolved
    sec_filing_index_url: ArchiveUrl | None; sec_primary_document_url: ArchiveUrl | None
    sec_filing_directory_url: ArchiveUrl | None                      # all None unless archive_cik_status == verified
    sec_presence: SecPresence; amends_filing_id: UUID | None
    stage_status: StageStatusSet; last_successful_stage: LastSuccessfulStage
    last_error_code: ErrorCode | None; processing_versions: ProcessingVersions

class FilingRef(ContractModel):
    filing_id: UUID; accession_number: Accession; form: str; filing_date: date; report_date: date | None
    archive_cik: CIK | None
    sec_primary_document_url: ArchiveUrl | None; sec_filing_index_url: ArchiveUrl | None   # None until verified
    joint_filers: list[IssuerRef] = []                               # other catalogued header filers (co-registrants)

class HttpProvenance(ContractModel):
    sec_source_url: SecUrl; retrieved_at: datetime; http_status: int
    etag: str | None; last_modified: str | None; content_type: str | None

class ProducerProvenance(ContractModel):
    producer_name: str; producer_version: str; producer_config_hash: Sha256

class StorageLocation(ContractModel):
    location_id: UUID; artifact_id: UUID; provider: StorageProvider; bucket: str; object_key: str
    storage_uri: StorageUri; codec: StorageCodec; stored_byte_size: int | None; is_primary: bool
    retention_class: RetentionClass; status: Literal["active", "missing", "deleted"]
    checksum_verified_at: datetime | None

class SourceArtifact(ContractModel):
    artifact_id: UUID; artifact_class: ArtifactClass; artifact_type: ArtifactType
    filing_id: UUID | None; issuer_id: UUID | None
    document_name: str | None; sec_document_type: str | None
    http: HttpProvenance | None                  # required iff artifact_class == original
    producer: ProducerProvenance | None          # required iff artifact_class == derived
    derived_from_artifact_id: UUID | None
    mime_type: str; byte_size: int = Field(ge=0); sha256: Sha256
    revision: int = Field(ge=1); supersedes_artifact_id: UUID | None
    status: ArtifactStatus; primary_location: StorageLocation | None

class PrimaryDocumentRef(ContractModel):            # result of IngestionPipeline.fetch_primary
    filing_id: UUID; header: FilingDocumentList; original_artifact_id: UUID; normalized_artifact_id: UUID
```

### 4.3a Corpus counts and retrieval readiness

```python
class CorpusPlan(ContractModel):                    # G §6.2 (metadata only)
    rules_version: str; corpus_start: date; corpus_end: date
    issuer_ids: list[UUID]; accessions: int                          # level 1: distinct accessions
    planned_documents: int; estimated_documents: int                 # level 2; estimated = not yet refined by headers
    target_min: int; target_max: int; safety_margin: Decimal
    within_target: bool; notes: list[str]

class CorpusCounts(ContractModel):                  # G §6.3 (verified; no index involved)
    corpus_manifest_id: UUID; verified_documents: int; excluded_documents: int
    by_exclusion_reason: dict[CorpusExclusionReason, int]
    by_form_family: dict[str, int]; by_filing_year: dict[int, int]; by_issuer: dict[UUID, int]
    co_registrant_documents: int; target_min: int; target_max: int

class CorpusReadiness(ContractModel):               # G §6.5 (M6 exit criterion)
    corpus_manifest_id: UUID; index_id: IndexId
    verified_documents: int; retrieval_ready_documents: int
    not_ready: list[UUID]                           # artifact IDs, each listed with its reason in the M6 report
    measured_at: datetime
```

### 4.4 Availability

```python
class LateNoticeAssessment(ContractModel):          # G §5.3.1 (v3, C-05); stored inside ExpectedCoverage; evidence classification only
    notice_presence: NoticePresence                 # dimension 1: same_report | period_unknown
    accession_number: Accession | None; form: str | None; filing_date: date | None
    period_of_report: date | None
    period_basis: Literal["header", "submissions_report_date", "document_text", "unknown"]
    notice_deadline: date                           # next business day after adjusted_due_date (Rule 12b-25(b)(1))
    timely: bool | None                             # None when the period is unknown
    representation: NtRepresentationStatus | None   # dimensions 2-3: joint status of the governing notice(s)
    representation_detail: list[RepresentationCheck]   # REP_EFFORT and REP_FILING_WITHIN, evaluated independently (C-06)
    representation_established: bool                # class 'established' (both_marked | manual_both_made | group_marked if D-39)
    evidence_completeness: Literal["complete", "incomplete"]; evidence_gaps: list[str]   # dimension 4
    report_outcome: ReportFilingOutcome             # dimension 5: Rule 12b-25(b)(2)(iii), independent of the notice
    outcome: LateNoticeOutcome                      # dimension 6
    extension_applied: bool; extended_due_date: date; regulatory_due_date: date; operational_anchor_date: date
    availability_reason: AvailabilityReason | None
    # validators: extension_applied ⇔ outcome in (extension_pending, extension_satisfied);
    #   extension_applied ⇒ timely and representation_established and report_outcome in (filed_within_extension,
    #   not_filed_extension_open); regulatory_due_date == (extended_due_date if extension_applied else adjusted_due_date);
    #   outcome == evidence_undetermined ⇒ evidence_completeness == incomplete

class RepresentationCheck(ContractModel):            # C-06 v3: one per Rule 12b-25(b)(2) representation
    rep_id: Literal["REP_EFFORT", "REP_FILING_WITHIN"]
    statement: Literal["a", "b"]
    status: RepresentationEvidenceStatus
    layout: Part2Layout
    label_offset: int | None; marker_offset: int | None; marker_glyph: str | None; marker_count: int
    # offsets are characters in the whitespace-collapsed normalized text (G §5.3.1)

class Part2Evidence(ContractModel):                 # C-06 parser output (nt_part2@3.0.0); persisted in late_filing_notice
    parser_version: Literal["nt_part2@3.0.0"]
    scope_status: Literal["found", "not_found", "ambiguous"]; layout: Part2Layout
    representation_detail: list[RepresentationCheck]; joint_status: NtRepresentationStatus
    unassociated_marker_count: int; notes: list[str]   # e.g. single_box_requires_review, unassociated_marker_in_scope

class ExpectedCoverage(ContractModel):
    status: ExpectedCoverageStatus
    deadline_class: Literal["large_accelerated", "accelerated", "other", "unknown"]
    last_periodic: FilingRef | None
    next_expected_form: Literal["10-K", "10-Q"] | None
    next_expected_period_end: date | None
    statutory_due_date: date | None                 # period end + 60/75/90 or 40/45 calendar days
    adjusted_due_date: date | None                  # Rule 0-3 roll-forward
    late_notice: LateNoticeAssessment | None
    regulatory_due_date: date | None                # adjusted, or extended only for extension_pending / extension_satisfied
    operational_due_date: date | None               # operational anchor + grace (G §5.3); 'overdue' only after it
    grace_calendar_days: int; calendar_version: str
    calendar_coverage: Literal["verified", "rules_only"]
    explanation: str = Field(max_length=500)

class LateFilingNoticeRecord(ContractModel):        # row of late_filing_notice
    filing_id: UUID; target_form_family: Literal["10-K", "10-Q"]
    period_of_report: date | None; period_basis: Literal["header", "submissions_report_date", "document_text", "unknown"]
    representation_status: NtRepresentationStatus; part2_layout: Part2Layout | None
    representation_detail: list[RepresentationCheck]
    parser_version: str | None
    excerpt: str | None = Field(None, max_length=300); reviewed_by: str | None; review_rationale: str | None

class DownloadTest(ContractModel):
    accession_number: Accession; url: ArchiveUrl; outcome: DownloadTestStatus
    http_status: int | None; artifact_id: UUID | None; smoke_sections_found: int | None; error_code: ErrorCode | None

class ConceptCoverage(ContractModel):
    group: str; present: bool; tag: str | None; unit: str | None
    period_start: date | None; period_end: date | None; accession_number: Accession | None; note: str | None

class AvailabilityResult(ContractModel):
    run_id: UUID; issuer_id: UUID; cik: CIK; rules_version: str; check_time: datetime
    window_start_date: date; window_end_date: date
    tenk_count: int; tenk_amendment_count: int; tenq_count: int; tenq_amendment_count: int; eightk_selected_count: int
    tenk_filing_dates: list[date]; tenq_filing_dates: list[date]; eightk_filing_dates: list[date]
    latest_tracked: FilingRef | None; latest_periodic: FilingRef | None
    expected_coverage: ExpectedCoverage
    primary_download_status: DownloadTestStatus; download_tests: list[DownloadTest]
    companyfacts_status: CompanyFactsStatus; core_concept_coverage: list[ConceptCoverage]
    xbrl_coverage_ratio: Decimal | None
    period_consistency_status: ConsistencyStatus; unit_consistency_status: ConsistencyStatus
    data_tier: DataTier | None; published_tier: PublishedTier; failure_reasons: list[AvailabilityReason]
    run_status: Literal["succeeded", "failed"]; last_success_at: datetime | None; is_stale: bool
```

### 4.5 Financial facts and calculations

```python
class FinancialFact(ContractModel):
    fact_id: UUID; issuer_id: UUID; cik: CIK
    taxonomy: str; tag: str; is_custom_taxonomy: bool; unit: str
    value_numeric: Decimal; decimals: str | None
    period_type: PeriodType; period_start: date | None; period_end: date; duration_days: int | None
    reported_fiscal_year: int | None; reported_fiscal_period: str | None
    form: str; filed_date: date; accession_number: Accession; filing_id: UUID | None; frame: str | None
    dimensions: dict[str, str]; dims_hash: Sha256
    source_kind: FactSourceKind; source_artifact_id: UUID; extraction_version: str; status: FactStatus

class PeriodSpec(ContractModel):
    kind: Literal["latest_fy", "fiscal_year", "latest_quarter", "fiscal_quarter", "latest_instant", "as_of"]
    # latest_instant = latest balance-sheet date among the latest 10-Q and 10-K (metric spec period 'inst(latest)')
    fiscal_year: int | None = None; fiscal_quarter: Literal[1, 2, 3] | None = None; as_of: date | None = None

class FactSelectionRequest(ContractModel):
    issuer_id: UUID; concept_group: str; period: ResolvedPeriod
    policy: FactSelectionPolicy; basis_accession: Accession | None = None

class FactSelection(ContractModel):
    selected: FinancialFact | None; candidates: list[FinancialFact]
    reason: Literal["basis_filing", "tag_precedence", "latest_filed", "earliest_filed", "missing", "conflict"]
    warnings: list[DataWarning]

class CalculationRequest(ContractModel):
    metric_id: str; issuer_id: UUID; period: PeriodSpec
    selection_policy: FactSelectionPolicy | None = None      # None → metric default
    params: dict[str, str] = {}

class CalcInput(ContractModel):
    role: str
    concept_group: str | None                 # set when the input is bound to a concept group
    fact: FinancialFact | None                # selected fact (None if missing)
    input_metric_id: str | None = None        # set when the input is another metric's output (e.g. total_debt_v1)
    input_calc_key: Sha256 | None = None
    candidates_considered: int; selection_reason: str; sec_filing_url: ArchiveUrl | None
    # validator: exactly one of concept_group / input_metric_id is set

class CalcStep(ContractModel):
    op: Literal["add", "sub", "mul", "div", "neg", "avg", "const", "identity", "rule"]
    operands: list[str]; result: Decimal | None
    rule_name: str | None = None              # e.g. 'debt_v1_rule' when op == 'rule'

class RoundingRule(ContractModel):
    display: Literal["percent", "currency_millions", "ratio", "currency"]; decimals: int; mode: Literal["ROUND_HALF_UP"]

class CalculationTrace(ContractModel):
    metric_id: str; formula_version: str; definition_hash: Sha256; engine_version: str
    period_label: str; period_start: date | None; period_end: date; selection_policy: FactSelectionPolicy
    inputs: list[CalcInput]; steps: list[CalcStep]; raw_value: Decimal | None
    rounding: RoundingRule; display_value: str | None; warnings: list[DataWarning]; computed_at: datetime

class CalculationResult(ContractModel):
    calc_id: UUID; calc_key: Sha256; metric_id: str; issuer_id: UUID
    period_basis: PeriodBasis; period_label: str
    value: Decimal | None; unit: str | None; status: CalcStatus
    warnings: list[DataWarning]; trace: CalculationTrace; citations: list[FilingRef]

class ComparisonRequest(ContractModel):
    metric_ids: list[str] = Field(min_length=1, max_length=6)
    issuer_ids: list[UUID] = Field(min_length=2, max_length=5)
    period: PeriodSpec
    alignment: Literal["same_fiscal_year_label", "latest_each"] = "same_fiscal_year_label"

class ComparisonResult(ContractModel):
    cells: list[CalculationResult]; alignment_notes: list[str]; non_comparability: list[DataWarning]
```

### 4.6 Documents and chunks

```python
class Locator(ContractModel):
    section_code: str; section_title: str | None; heading_path: list[str]
    anchor_id: str | None; page_hint: str | None; table_index: int | None
    char_start: int = Field(ge=0); char_end: int; crosses_section: bool = False

class DocumentSection(ContractModel):
    section_id: UUID; filing_id: UUID; source_artifact_id: UUID; normalized_artifact_id: UUID
    section_code: str; section_title: str | None; ordinal: int; char_start: int; char_end: int
    anchor_id: str | None; page_hint: str | None; heading_path: list[str]
    text_sha256: Sha256; char_count: int; token_estimate: int
    extraction_method: SectionExtractionMethod; extraction_confidence: Confidence; flags: list[str]
    parser_name: str; parser_version: str

class Chunk(ContractModel):
    chunk_id: UUID; section_id: UUID; filing_id: UUID
    source_artifact_id: UUID; normalized_artifact_id: UUID; chunk_set_artifact_id: UUID
    chunker_id: str; ordinal_in_section: int; char_start: int; char_end: int
    content_type: ChunkContentType; text_sha256: Sha256; embed_text_sha256: Sha256; token_estimate: int
    locator: Locator; duplicate_of_chunk_id: UUID | None

class ChunkText(ContractModel):          # one JSONL line in a chunk_set artifact
    chunk_id: UUID; text: str; embed_text: str
```

### 4.7 Retrieval, evidence and citations

```python
class RetrievalFilters(ContractModel):
    issuer_ids: list[UUID] = Field(min_length=1, max_length=12)
    form_families: list[FormFamily] | None = None; include_amendments: bool = True
    filing_date_from: date | None = None; filing_date_to: date | None = None
    report_period_from: date | None = None; report_period_to: date | None = None
    fiscal_years: list[int] | None = None; section_codes: list[str] | None = None
    content_types: list[ChunkContentType] | None = None; accessions: list[Accession] | None = None

class RetrievalRequest(ContractModel):
    query_text: str = Field(min_length=1, max_length=1000); filters: RetrievalFilters
    mode: Literal["hybrid", "dense", "lexical"] = "hybrid"
    dense_k: int = Field(40, ge=1, le=200); lexical_k: int = Field(40, ge=1, le=200)
    final_k: int = Field(8, ge=1, le=30); rrf_k: int = Field(60, ge=1)
    per_issuer_min: int = Field(0, ge=0, le=5); collapse_duplicates: bool = True
    index_id: IndexId | None = None            # None → serving index

class RetrievalScores(ContractModel):
    dense_rank: int | None; dense_score: float | None
    lexical_rank: int | None; lexical_score: float | None
    rrf_score: float; final_rank: int

class RetrievedChunk(ContractModel):
    chunk_id: UUID; point_id: UUID; index_id: IndexId
    text: str; text_sha256: Sha256
    issuer: IssuerRef                  # attributed issuer = first request-scope issuer contained in the point's issuer_ids
    co_issuers: list[IssuerRef] = []   # other catalogued filers of the same (co-registrant) filing
    filing: FilingRef; form_family: FormFamily
    report_period_end: date | None; fiscal_year: int | None
    section_code: str; section_title: str | None; content_type: ChunkContentType; locator: Locator
    scores: RetrievalScores; injection_risk: Literal["none", "low", "high"]

class EvidenceSufficiency(ContractModel):
    sufficient: bool; per_issuer: dict[UUID, bool]; reasons: list[str]

class RetrievalDiagnostics(ContractModel):
    dense_candidates: int; lexical_candidates: int; fused_candidates: int
    collapsed_duplicates: int; broadened: bool; latency_ms: int

class RetrievalResult(ContractModel):
    request_hash: Sha256; index_id: IndexId; items: list[RetrievedChunk]
    sufficiency: EvidenceSufficiency; diagnostics: RetrievalDiagnostics

class EvidenceItem(ContractModel):
    label: EvidenceLabel; kind: EvidenceKind
    chunk: RetrievedChunk | None = None; fact: FinancialFact | None = None
    calculation: CalculationResult | None = None; catalogue: CatalogueEntry | None = None
    # validator: exactly one payload matching kind

class CitationValidation(ContractModel):
    status: CitationValidationStatus; checks: dict[str, bool]; errors: list[ErrorCode]

class Citation(ContractModel):
    citation_no: int = Field(ge=1); evidence_label: EvidenceLabel; kind: EvidenceKind
    issuer: IssuerRef
    accession_number: Accession | None; form: str | None; filing_date: date | None   # required unless kind == catalogue
    report_period_end: date | None; section_code: str | None; section_title: str | None
    sec_document_url: ArchiveUrl | None; sec_filing_index_url: ArchiveUrl | None      # required unless kind == catalogue
    anchor_id: str | None; page_hint: str | None
    quote_excerpt: str | None = Field(None, max_length=300)   # verbatim from chunk text (kind == chunk only)
    chunk_id: UUID | None; fact_id: UUID | None; calc_id: UUID | None
    catalogue_checked_at: datetime | None = None              # kind == catalogue: the availability run time cited
    joint_filers: list[IssuerRef] = []                        # co-registrants named with the citation
    validation: CitationValidation
    # validator: kind in (chunk, fact, calculation) ⇒ accession_number, form, filing_date present;
    #            URLs present ⇔ the filing's archive_cik_status == verified (always true for kind == chunk, because
    #            documents are only fetched from a verified archive path); a fact/calculation citation of an
    #            unverified filing carries no URL and the warning code CITATION_URL_UNVERIFIED (H §8.2 V4);
    #            kind == calculation ⇒ filing fields describe the basis filing (all input filings are listed in
    #            CalculationResult.citations); kind == catalogue ⇒ issuer + checked_at

class CitationReport(ContractModel):
    citations: list[Citation]; invalid_labels: list[str]
    uncited_sentences: list[int]; unsupported_numbers: list[str]; violations: list[ErrorCode]
```

### 4.8 Answers, warnings, tools

```python
class DataWarning(ContractModel):
    code: WarningCode; message: str = Field(max_length=300)
    issuer_id: UUID | None = None; details: dict[str, JsonScalar] = {}

class AnswerEnvelope(ContractModel):
    query_run_id: UUID; status: RunStatus
    answer_markdown: str | None            # sanitized; citation markers rendered as [n]
    citations: list[Citation]; calculations: list[CalculationResult]
    warnings: list[DataWarning]; freshness: list[IssuerFreshness]
    refusal: RefusalInfo | None; disclaimer: str; trace_id: str | None

class ToolError(ContractModel):
    code: ErrorCode; message: str = Field(max_length=300); retryable: bool
    details: dict[str, JsonScalar] = {}

class ToolRequest(ContractModel, Generic[A]):
    tool: ToolName
    call_id: str = Field(pattern=r"^(s[1-6]r?|b1|c[1-2])$")
        # s1–s6 plan steps, s{n}r the single retry of step n, b1 the broadened retrieval, c1–c2 critic validation.
        # Executor dispatches (s*, s*r, b1) count toward max_tool_calls = 8; critic calls (c*) do not.
    args: A
    timeout_s: float = Field(gt=0, le=30)

class ToolResponse(ContractModel, Generic[R]):
    tool: ToolName; call_id: str; status: Literal["ok", "partial", "error"]
    data: R | None; error: ToolError | None; warnings: list[DataWarning]
    duration_ms: int; tool_version: str
    # validator: status == "error" ⇔ error is not None and data is None
```

`WarningCode` values: exactly the list in conventions §3.6a.

### 4.9 Evaluation runs and freezes (R2-01)

```python
class FreezeSpec(ContractModel):
    freeze_kind: EvaluationFreezeKind; name: str
    dataset_version: str; errata_version: str; binding_version: str; gold_version: str   # C-08: pinned, completely frozen sets
    frozen_config: dict[str, JsonScalar | list[JsonScalar] | dict[str, JsonScalar]]   # the kind's frozen fields (L §3.4)
    selection_report_artifact_id: UUID | None; dev_run_ids: list[UUID]
    parent_freeze_id: UUID | None = None; supersedes_freeze_id: UUID | None = None; frozen_by: str

class EvaluationFreezeRecord(FreezeSpec):
    freeze_id: UUID; config_hash: Sha256; git_commit: str; frozen_at: datetime
    case_set_digest: Sha256; binding_set_digest: Sha256; gold_set_digest: Sha256   # computed by the database (C-08)

class EvalRunSpec(ContractModel):
    name: str; protocol: EvaluationProtocol; case_selection: CaseSelection
    case_ids: list[str] | None = None               # required iff case_selection == custom; the runner always stores the
                                                    # resolved list in evaluation_run.case_ids (C-08)
    binding_version: str; gold_version: str         # must equal the freeze's when freeze_id is set (database guard)
    freeze_id: UUID | None = None                   # required for heldout/all, and for custom lists containing held-out cases
    corpus_manifest_id: UUID; index_id: IndexId | None; chunker_id: str | None; retriever_mode: RetrieverMode | None
    prompt_strategy: PromptStrategy | None; model_id: str | None; decoding_config: dict[str, JsonScalar]
    # validator: dev runs may omit freeze_id; any held-out case ⇒ freeze_id; enforced again by the database guard (E §3.14)
```

---

## 5. Tool contracts

All tools are deterministic, read-only, idempotent and side-effect-free except for caching (`calculate_metric` persists a `calculation_result` keyed by `calc_key`; repeated calls return the same row). Each tool has a fixed timeout; on timeout the executor records `TOOL_TIMEOUT` and continues with the remaining steps.

| Tool | Args model | Result model | Timeout | Error codes | Used by |
|---|---|---|---|---|---|
| `catalogue_lookup` | `CatalogueLookupArgs{issuer_ids: list[UUID] (1–12) \| None, name_query: str (≤ 100) \| None, include_availability: bool = True}` | `CatalogueLookupResult{entries: list[CatalogueEntry]}` | 3 s | `INPUT_INVALID_ISSUER`, `TOOL_FAILED` | planner steps, catalogue questions, freshness warnings |
| `filing_registry_lookup` | `FilingLookupArgs{issuer_ids (1–5), form_families = [10-K, 10-Q], filing_date_from/to, report_period_from/to, latest_n: 1–12 = 4, only_indexed = True}` | `FilingLookupResult{filings: list[Filing]}` | 3 s | `INPUT_INVALID_ISSUER`, `TOOL_FAILED` | "latest 10-K", strategy-change and amendment questions |
| `hybrid_retrieve` | `RetrievalRequest` (issuer IDs ⊆ scope) | `RetrievalResult` | 10 s | `INDEX_NOT_READY`, `QDRANT_UNAVAILABLE`, `EMBED_FAILED`, `RETRIEVAL_EMPTY`, `RETRIEVAL_INSUFFICIENT` | all narrative intents |
| `financial_fact_lookup` | `FactLookupArgs{issuer_id, concept_group \| taxonomy_tag, period: PeriodSpec, policy: FactSelectionPolicy \| None}` | `FactSelection` | 3 s | `FACTS_NOT_AVAILABLE`, `FACTS_CONFLICT` | "what was reported revenue" style questions |
| `calculate_metric` | `CalculationRequest` | `CalculationResult` | 5 s | `CALC_UNKNOWN_METRIC`, `CALC_MISSING_INPUT`, `CALC_PERIOD_MISMATCH`, `CALC_UNIT_MISMATCH`, `CALC_DIVISION_BY_ZERO`, `CALC_NOT_MEANINGFUL` | financial intents |
| `compare_metrics` | `ComparisonRequest` | `ComparisonResult` | 10 s | as `calculate_metric` + `INPUT_TOO_MANY_ISSUERS` | comparison intents |
| `validate_citations` | `CitationValidationArgs{draft: DraftAnswer, evidence: list[EvidenceItem], calculations: list[CalculationResult], scope_issuer_ids: list[UUID]}` | `CitationReport` | 3 s | `CITATION_*` codes (as findings, not failures) | critic only (not plannable) |

Planner-visible tools are the first six. Argument validation happens twice: when the plan is validated (schema + scope) and when the executor dispatches (schema), so an invalid plan never reaches a tool.

Issuer limits: the session selection is ≤ 5 issuers (D-35), which bounds `filing_registry_lookup` (1–5), `calculate_metric` (1) and `compare_metrics` (2–5). Only `catalogue_lookup` and `hybrid_retrieve` accept up to 12 issuers, used exclusively for industry-research scope without a selection (D-37); for that scope the executor sets `per_issuer_min = 1` and `final_k = min(max(8, 2 × n_issuers), 24)`.

---

## 6. Error model

```python
class ErrorPayload(ContractModel):            # serialized form stored in JSONB columns and traces
    code: ErrorCode; retryable: bool; user_message: str = Field(max_length=300)
    details: dict[str, JsonScalar] = {}

class CIIError(Exception):                    # raised in code; .to_payload() -> ErrorPayload
    code: ErrorCode; retryable: bool; user_message: str; details: dict[str, JsonScalar]
class SecError(CIIError): ...
class StorageError(CIIError): ...
class ParseError(CIIError): ...
class FactsError(CIIError): ...
class CalculationError(CIIError): ...
class IndexingError(CIIError): ...
class ModelError(CIIError): ...
class ToolInputError(CIIError): ...
class PolicyError(CIIError): ...
```

Propagation rules:

1. Adapters catch library exceptions (httpx, botocore, psycopg, qdrant-client, openai) and raise the matching `CIIError` with a code from conventions §3.7. No raw library exception crosses a module boundary.
2. Job runner: `retryable = True` → requeue with back-off (attempts < max); `False` → `failed`; attempts exhausted → `dead_letter`. Every outcome writes an `ingestion_event`.
3. Tools: `CIIError` → `ToolResponse(status="error", error=ToolError(...))`; the executor never raises.
4. Graph: node failures become `ErrorRecord`s in state; terminal mapping to `RunStatus` per I §5.
5. UI: shows `user_message` and the warning catalogue (J §6); never stack traces.
6. Logs/traces: `code`, `retryable`, redacted `details`, correlation IDs (`query_run_id`, `job_id`, `trace_id`).

---

## 7. Contract versioning

* `CONTRACT_VERSION` (semantic) in `cii/contracts/__init__.py`; Qdrant payload model `PayloadV1` and job payload models are contracts too.
* `cii contracts export` writes JSON Schemas to `schemas/` (committed). CI compares them with the committed snapshot: additive optional fields → minor bump; anything else → major bump + ADR amendment.
* Persisted JSONB documents carry a `schema_version` field when their model can evolve (`plan.v1`, `trace.v1`, `payload.v1`).

---

## 8. Ownership for parallel implementation

| Work stream | Modules | First deliverable | Contract dependencies |
|---|---|---|---|
| Shared (both, first) | `contracts`, `platform` (config, db, object store, jobs, model gateway stubs) | contracts package + JSON Schemas + migration 0001–0004 | — |
| Stream A — data plane | `sec`, `catalogue`, `registry`, `ingestion`, `xbrl` | M2–M5 | contracts §4.1–4.6 (incl. §4.3a) |
| Stream B — intelligence plane | `indexing`, `retrieval`, `finance`, `evaluation`, `guardrails`, `observability` | M6–M7 | contracts §4.3a, §4.5–4.9 |
| Joint after M6 gate | `agents`, `app_services`, `app/` | M8–M9 | all |

Each stream works against fakes of the other stream's interfaces (`tests/fakes/`), so neither blocks the other; integration happens at milestone gates (O §2).
