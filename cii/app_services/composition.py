"""Composition root (F §6 rule 1): the only place that turns ``Settings`` into objects.

``build_application`` constructs every domain service once, over PostgreSQL repositories when a
database is configured and in-memory repositories otherwise (development and tests).
``build_container`` derives the facades of the HTTP API from it and ``build_worker`` the job
worker. Nothing here contacts a provider: adapters connect lazily on first use.

Every live-operation gate of ADR-0017 is read from ``Settings`` here and nowhere else:

* SEC egress           -> ``HttpSecClient(egress_authorized=settings.sec_egress_authorized)``
* object-store writes  -> ``ArtifactRegistryService(writes_authorized=...)``; an unconfigured store
                          refuses every operation
* Qdrant writes        -> ``QdrantVectorStore(writes_authorized_for=settings.qdrant_writes_...)``

Optional capabilities are built only when everything they need is configured, and the reason
is recorded otherwise (``Application.unavailable``), so the API starts with any subset of
providers and reports the rest honestly instead of failing later:

* retrieval needs the Qdrant store, the embedding service and the D06 physical layout (an open
  owner gate with no default);
* research chat additionally needs the chat service and its measured context window.

``Overrides`` replaces provider adapters for tests and the offline end-to-end check. An adapter
passed there carries its own gate configuration (for example a fake Qdrant store built with
writes allowed); the process entry points (``cii.api.main``, ``cii.cli.worker``) never pass
overrides, so in a deployment every gate comes from ``Settings``.
"""

from __future__ import annotations

import logging
import secrets
import tempfile
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import BinaryIO
from uuid import UUID

import httpx

from cii.agents.agent import ResearchAgentImpl
from cii.agents.models import AgentConfig
from cii.agents.prompts import PromptLibrary
from cii.agents.query import QueryRunQueryImpl
from cii.agents.repo import InMemoryQueryRunRepository, PostgresQueryRunRepository
from cii.agents.scope_classifier import CatalogueMentionFinder, LlmScopeClassifier
from cii.app_services.catalogue import CatalogueAppService, FinanceAppService
from cii.app_services.container import ApiLimits, ServiceContainer
from cii.app_services.providers import (
    StorageTarget,
    build_chat_model,
    build_database,
    build_embedder,
    build_object_store,
    build_token_counter,
)
from cii.app_services.public_views import PublicReadService
from cii.app_services.research import ResearchAppService, ResearchRunner
from cii.app_services.sessions import (
    InMemorySessionRepository,
    PostgresSessionRepository,
    VisitorSessionService,
)
from cii.app_services.status import ProviderConfiguration, SystemStatusService, VisitorAdvisory
from cii.app_services.traces import TraceAppService
from cii.catalogue.availability import RuleBasedAvailabilityService
from cii.catalogue.discovery import RuleBasedDiscoveryService
from cii.catalogue.eligibility import RuleBasedEligibilityService
from cii.catalogue.item1 import Item1ExcerptProvider
from cii.catalogue.pg_repo import PostgresCatalogueReadModel, PostgresCatalogueRepository
from cii.catalogue.query import RepositoryCatalogueQuery
from cii.catalogue.readmodel import InMemoryCatalogueReadModel
from cii.catalogue.registrants import DEFAULT_SNAPSHOT, SecRegistrantDirectory
from cii.catalogue.repo import InMemoryCatalogueRepository
from cii.catalogue.rules import load_availability_rules, load_eligibility_rules
from cii.config import ConfigurationError, Settings
from cii.contracts.agent import CapabilityFlags, ChatCapabilityFlags
from cii.contracts.app_views import ServiceMode
from cii.contracts.enums import ErrorCode, StorageProvider
from cii.contracts.errors import CIIError, StorageError
from cii.contracts.issuer import IssuerRef
from cii.finance.catalogue import (
    NORMATIVE_CATALOGUE,
    SUBSTITUTE_CATALOGUE,
    SUPPLEMENTARY_CATALOGUE,
    YamlMetricCatalogue,
)
from cii.finance.catalogue import load_concept_groups as load_finance_concept_groups
from cii.finance.engine import DeterministicCalculationEngine
from cii.finance.periods import FactBackedPeriodResolver
from cii.finance.repo import InMemoryCalculationRepository, PostgresCalculationRepository
from cii.finance.standard_metrics import StandardMetrics
from cii.guardrails.evidence_sanitizer import EvidenceSanitizerImpl
from cii.guardrails.input_guard import InputGuardImpl
from cii.guardrails.output_guard import OutputGuardImpl
from cii.guardrails.scope_policy import RulesScopePolicy
from cii.indexing.repo import InMemoryIndexRepository, PostgresIndexRepository
from cii.indexing.service import IndexingConfig, IndexServiceImpl
from cii.ingestion.chunking.config import load_chunking_config
from cii.ingestion.dense_units import (
    PLANNER_VERSION,
    SERIALIZER_VERSION,
    TokenBudgetDenseUnitPlanner,
)
from cii.ingestion.models import IngestionConfig, WeekdayDisseminationWindow
from cii.ingestion.pipeline import IngestionPipelineService
from cii.ingestion.reader import ArtifactChunkTextReader
from cii.ingestion.repo import (
    InMemoryDenseUnitRepository,
    InMemoryDocumentRepository,
    PostgresDenseUnitRepository,
    PostgresDocumentRepository,
)
from cii.platform.clock import Clock, SystemClock
from cii.platform.db import SqlAlchemyDatabase, TransactionalDatabase
from cii.platform.jobs.events import InMemoryJobEventLog, JobEventLog, PostgresJobEventLog
from cii.platform.jobs.queue import InMemoryJobQueue, JobQueue, PostgresJobQueue
from cii.platform.models.gateway import ChatModel
from cii.platform.models.tokenizer import TokenCounter
from cii.platform.objectstore.base import ObjectMeta, ObjectStore, PutResult
from cii.platform.objectstore.codec import StorageCodec
from cii.platform.ratelimit import SEC_HARD_CEILING_PER_SECOND, TokenBucket
from cii.platform.vectorstore.qdrant_search import QdrantStoreConfig, QdrantVectorStore
from cii.platform.vectorstore.search_port import DenseLayout, VectorIndexStore
from cii.registry.artifacts import ArtifactRegistryService
from cii.registry.filings import FilingRegistryService
from cii.registry.repo import InMemoryArtifactStore, InMemoryFilingStore
from cii.registry.repo_pg import PostgresArtifactStore, PostgresFilingStore
from cii.retrieval.citations import CitationBuilderImpl, CitationValidatorImpl
from cii.retrieval.hybrid import HybridRetrieverImpl
from cii.retrieval.ports import ChunkUrlIndex, QueryEmbedder
from cii.sec.cache import InMemorySecCache, JsonFileSecCache, SecCache
from cii.sec.client import HttpSecClient
from cii.sec.log import InMemorySecRequestLog, PostgresSecRequestLog, SecRequestLog
from cii.sec.urls import EdgarUrls
from cii.xbrl.concept_groups import default_projection
from cii.xbrl.concept_groups import load_concept_groups as load_xbrl_concept_groups
from cii.xbrl.repo import InMemoryFactRepository, PostgresFactRepository
from cii.xbrl.selector import DeterministicFactSelector
from cii.xbrl.service import CompanyFactsService

_log = logging.getLogger(__name__)

# Embedding inputs are sent verbatim: no instruction prefix, no normalisation (D06 manifest field).
PREPROCESSING_VERSION = "bge_raw_v1"
_UNCONFIGURED_BUCKET = "unconfigured"


class UnconfiguredObjectStore:
    """Stands in when no artifact storage is configured: every operation is refused.

    Reads of registry metadata keep working; only byte access fails, with a retryable
    ``STORE_READ_FAILED``/``STORE_WRITE_FAILED`` naming the missing configuration.
    """

    def _refuse(self, code: ErrorCode) -> StorageError:
        return StorageError(
            code,
            retryable=False,
            user_message="Artifact storage is not configured.",
            details={"failure": "object_store_not_configured"},
        )

    def put(self, key: str, src: BinaryIO, *, content_type: str, codec: StorageCodec) -> PutResult:
        raise self._refuse(ErrorCode.STORE_WRITE_FAILED)

    def get(self, key: str) -> BinaryIO:
        raise self._refuse(ErrorCode.STORE_READ_FAILED)

    def head(self, key: str) -> ObjectMeta | None:
        raise self._refuse(ErrorCode.STORE_READ_FAILED)

    def delete(self, key: str) -> None:
        raise self._refuse(ErrorCode.STORE_WRITE_FAILED)

    def iter_keys(self, prefix: str) -> Iterator[str]:
        raise self._refuse(ErrorCode.STORE_READ_FAILED)


# Dense-unit generation of new indexes: the ``e<N>`` of ``c2_v1_e<N>`` (spec v2.0.0 collection names).
# c2_v1_e1 (planner v1) is generation 1; indexes built by planner v2 are generation 2. The bootstrap
# refuses an index id whose suffix disagrees, so the manifest and the collection name always agree.
DENSE_GENERATION = 2

@dataclass(frozen=True, slots=True)
class ObjectStoreBinding:
    store: ObjectStore
    target: StorageTarget
    writes_authorized: bool
    configured: bool = True


@dataclass(frozen=True, slots=True)
class Overrides:
    """Adapter replacements for tests and offline checks. The only entry point that passes one is
    ``cii.cli.availability_refresh``: an observing wrapper around the SEC transport (it records each
    response status as evidence of a real SEC request and changes nothing)."""

    database: TransactionalDatabase | None = None
    use_database: bool = True  # False: in-memory repositories even if a URL is configured
    sec_transport: httpx.BaseTransport | None = None
    chat: ChatModel | None = None
    embedder: QueryEmbedder | None = None
    vector_store: VectorIndexStore | None = None
    object_store: ObjectStoreBinding | None = None
    token_counter: TokenCounter | None = None
    clock: Clock | None = None
    candidate_ciks: Sequence[str] = ()


class _CatalogueDirectory:
    """``IssuerDirectory`` (retrieval) over the catalogue: names for citations, never invented."""

    def __init__(self, catalogue: RepositoryCatalogueQuery) -> None:
        self._catalogue = catalogue

    def refs(self, issuer_ids: Sequence[UUID]) -> dict[UUID, IssuerRef]:
        found: dict[UUID, IssuerRef] = {}
        for issuer_id in issuer_ids:
            try:
                found[issuer_id] = self._catalogue.get_entry(issuer_id).issuer
            except CIIError:
                continue  # unknown issuer: the citation builder falls back to registry data
        return found


@dataclass
class Application:
    """Every constructed service of one process. Built by ``build_application``."""

    settings: Settings
    clock: Clock
    database: TransactionalDatabase | None
    urls: EdgarUrls
    sec: HttpSecClient
    object_store: ObjectStoreBinding
    filings: FilingRegistryService
    artifacts: ArtifactRegistryService
    catalogue_repo: InMemoryCatalogueRepository | PostgresCatalogueRepository
    catalogue: RepositoryCatalogueQuery
    eligibility: RuleBasedEligibilityService
    discovery: RuleBasedDiscoveryService
    availability: RuleBasedAvailabilityService
    facts: CompanyFactsService
    selector: DeterministicFactSelector
    metrics: YamlMetricCatalogue
    engine: DeterministicCalculationEngine
    standard_metrics: StandardMetrics
    documents: InMemoryDocumentRepository | PostgresDocumentRepository
    dense_units: InMemoryDenseUnitRepository | PostgresDenseUnitRepository
    chunk_texts: ArtifactChunkTextReader
    planner: TokenBudgetDenseUnitPlanner
    ingestion: IngestionPipelineService
    jobs: JobQueue
    job_events: JobEventLog
    query_runs: InMemoryQueryRunRepository | PostgresQueryRunRepository
    run_query: QueryRunQueryImpl
    chat: ChatModel | None
    embedder: QueryEmbedder | None
    vector_store: VectorIndexStore | None
    index_service: IndexServiceImpl | None
    retriever: HybridRetrieverImpl | None
    agent: ResearchAgentImpl | None
    unavailable: dict[str, str] = field(default_factory=dict)
    closers: list[Callable[[], None]] = field(default_factory=list)

    def close(self) -> None:
        for close in reversed(self.closers):
            try:
                close()
            except Exception:  # noqa: BLE001 - shutdown must close every resource it can
                _log.warning("resource did not close cleanly")


def _work_dir(settings: Settings) -> tuple[Path, bool]:
    if settings.work_dir:
        root = Path(settings.work_dir)
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        return root, True
    return Path(tempfile.mkdtemp(prefix="cii-work-")), False


def _object_store(settings: Settings, overrides: Overrides) -> ObjectStoreBinding:
    if overrides.object_store is not None:
        return overrides.object_store
    built = build_object_store(settings)
    if built is None:
        return ObjectStoreBinding(
            store=UnconfiguredObjectStore(),
            target=StorageTarget(provider=StorageProvider.local.value, bucket=_UNCONFIGURED_BUCKET),
            writes_authorized=False,
            configured=False,
        )
    store, target = built
    return ObjectStoreBinding(
        store=store, target=target, writes_authorized=settings.object_store_writes_authorized
    )


def _vector_store(settings: Settings, overrides: Overrides) -> VectorIndexStore | None:
    if overrides.vector_store is not None:
        return overrides.vector_store
    if settings.missing_qdrant_requirements():
        return None
    return QdrantVectorStore(
        QdrantStoreConfig.from_settings(settings),
        writes_authorized_for=settings.qdrant_writes_authorized_for,
    )


def _capabilities(settings: Settings) -> CapabilityFlags:
    return CapabilityFlags(
        chat=ChatCapabilityFlags(max_context_tokens=settings.iit_chat_max_context_tokens)
    )


def secret_values(settings: Settings) -> tuple[str, ...]:
    """Configured secrets the output guard must never let through (kept in memory only)."""
    values = (
        settings.iit_api_key,
        settings.iit_embedding_api_key,
        settings.qdrant_api_key,
        settings.object_store_secret_access_key,
        settings.object_store_access_key_id,
        settings.session_hmac_key,
    )
    return tuple(value for value in values if value)


def _registrant_directory(catalogue: RepositoryCatalogueQuery) -> SecRegistrantDirectory | None:
    """SEC registrants outside the catalogue (2026-12-02). Recognition is an aid: if the snapshot cannot
    be read the agent runs without it and a question naming such a company is handled as before."""

    def catalogued(cik: str) -> bool:
        try:
            catalogue.get_entry(cik)
        except CIIError:
            return False
        return True

    try:
        return SecRegistrantDirectory.load(DEFAULT_SNAPSHOT, is_catalogued=catalogued)
    except (OSError, ValueError) as exc:
        _log.warning("sec registrant snapshot unavailable", extra={"error_type": type(exc).__name__})
        return None


def _company_name(app: Application) -> Callable[[UUID], str | None]:
    """Catalogue names for the trace dashboard (public SEC registrant names); None when unknown."""

    def name(issuer_id: UUID) -> str | None:
        try:
            return app.catalogue.get_entry(issuer_id).issuer.name
        except CIIError:
            return None

    return name


def build_application(settings: Settings, *, overrides: Overrides | None = None) -> Application:
    """Construct every service once. Contacts no provider."""
    overrides = overrides or Overrides()
    clock = overrides.clock or SystemClock()
    closers: list[Callable[[], None]] = []
    unavailable: dict[str, str] = {}

    database: TransactionalDatabase | None
    if overrides.database is not None:
        database = overrides.database
    elif overrides.use_database:
        built_db: SqlAlchemyDatabase | None = build_database(settings)
        database = built_db
        if built_db is not None:
            closers.append(built_db.dispose)
    else:
        database = None

    # --- SEC ---------------------------------------------------------------------------------
    work, persistent = _work_dir(settings)
    cache: SecCache = JsonFileSecCache(work / "sec-cache") if persistent else InMemorySecCache()
    request_log: SecRequestLog = (
        PostgresSecRequestLog(database) if database is not None else InMemorySecRequestLog()
    )
    urls = EdgarUrls()
    rate = settings.sec_requests_per_second
    sec = HttpSecClient(
        user_agent=settings.sec_user_agent,
        egress_authorized=settings.sec_egress_authorized,
        staging_dir=work / "sec-staging",
        cache=cache,
        request_log=request_log,
        clock=clock,
        rate_limiter=TokenBucket(rate, rate, hard_ceiling_per_second=SEC_HARD_CEILING_PER_SECOND),
        urls=urls,
        transport=overrides.sec_transport,
    )
    if not settings.sec_egress_authorized:
        unavailable["sec"] = "SEC requests are not authorized (CII_SEC_EGRESS_AUTHORIZED)."

    # --- registry ------------------------------------------------------------------------------
    binding = _object_store(settings, overrides)
    if not binding.configured:
        unavailable["object_store"] = "Artifact storage is not configured."
    elif not binding.writes_authorized:
        unavailable["object_store_writes"] = "Artifact uploads are not authorized for this bucket."
    if database is not None:
        filing_store: InMemoryFilingStore | PostgresFilingStore = PostgresFilingStore(database)
        artifact_store: InMemoryArtifactStore | PostgresArtifactStore = PostgresArtifactStore(
            database
        )
    else:
        filing_store, artifact_store = InMemoryFilingStore(), InMemoryArtifactStore()
    filings = FilingRegistryService(filing_store, urls=urls, clock=clock)
    artifacts = ArtifactRegistryService(
        artifact_store,
        binding.store,
        filings=filings,
        clock=clock,
        provider=StorageProvider(binding.target.provider),
        bucket=binding.target.bucket,
        writes_authorized=binding.writes_authorized,
    )

    # --- facts and catalogue ---------------------------------------------------------------------
    fact_repo: InMemoryFactRepository | PostgresFactRepository = (
        PostgresFactRepository(database) if database is not None else InMemoryFactRepository()
    )
    xbrl_groups = load_xbrl_concept_groups()
    facts = CompanyFactsService(fact_repo, filings=filings, clock=clock, groups=xbrl_groups)
    selector = DeterministicFactSelector(fact_repo, xbrl_groups)

    catalogue_repo: InMemoryCatalogueRepository | PostgresCatalogueRepository
    if database is not None:
        catalogue_repo = PostgresCatalogueRepository(database)
        read_model: InMemoryCatalogueReadModel | PostgresCatalogueReadModel = (
            PostgresCatalogueReadModel(database)
        )
    else:
        catalogue_repo = InMemoryCatalogueRepository()
        read_model = InMemoryCatalogueReadModel(catalogue_repo, filings=filings, facts=facts)
    catalogue = RepositoryCatalogueQuery(
        read_model=read_model, repo=catalogue_repo, filings=filings, clock=clock
    )
    eligibility_rules = load_eligibility_rules()
    availability_rules = load_availability_rules()
    item1_excerpts = Item1ExcerptProvider(filings)
    eligibility = RuleBasedEligibilityService(
        catalogue_repo,
        eligibility_rules,
        clock=clock,
        filings=filings,
        item1_excerpts=item1_excerpts,
    )

    # --- documents and ingestion -------------------------------------------------------------------
    if database is not None:
        documents: InMemoryDocumentRepository | PostgresDocumentRepository = (
            PostgresDocumentRepository(database)
        )
        dense_units: InMemoryDenseUnitRepository | PostgresDenseUnitRepository = (
            PostgresDenseUnitRepository(database)
        )
        job_events: JobEventLog = PostgresJobEventLog(database)
        jobs: JobQueue = PostgresJobQueue(database, clock)
    else:
        memory_documents = InMemoryDocumentRepository()
        documents = memory_documents
        dense_units = InMemoryDenseUnitRepository(memory_documents)
        job_events = InMemoryJobEventLog(clock)
        jobs = InMemoryJobQueue(clock)
    ingestion = IngestionPipelineService(
        sec=sec,
        urls=urls,
        filings=filings,
        artifacts=artifacts,
        documents=documents,
        events=job_events,
        clock=clock,
        config=IngestionConfig(
            chunking=load_chunking_config(), default_chunker_ids=settings.ingest_chunker_ids
        ),
        dissemination=WeekdayDisseminationWindow(),
    )
    availability = RuleBasedAvailabilityService(
        repo=catalogue_repo,
        rules=availability_rules,
        filings=filings,
        sec=sec,
        facts=facts,
        artifacts=artifacts,
        ingestion=ingestion,
        clock=clock,
        fact_projection=default_projection(xbrl_groups),  # E-12: covers companyfacts_refresh
    )
    discovery = RuleBasedDiscoveryService(
        repo=catalogue_repo,
        sec=sec,
        filings=filings,
        artifacts=artifacts,
        eligibility=eligibility,
        eligibility_rules=eligibility_rules,
        availability_rules=availability_rules,
        clock=clock,
        candidate_ciks=tuple(overrides.candidate_ciks) or settings.discovery_seed_ciks,
        track_inactive_filings=settings.discovery_track_inactive_filings,
    )
    chunk_texts = ArtifactChunkTextReader(documents, artifacts)
    item1_excerpts.bind(documents, chunk_texts)
    token_counter = overrides.token_counter or build_token_counter(settings)
    planner = TokenBudgetDenseUnitPlanner(
        token_counter,
        settings.dense_unit_token_budget,
        repository=dense_units,
        chunk_texts=chunk_texts,
    )
    if settings.dense_unit_token_budget is None or token_counter is None:
        unavailable["dense_units"] = (
            "Dense-unit planning needs the approved token budget and the pinned tokenizer."
        )

    # --- finance ---------------------------------------------------------------------------------
    metrics = YamlMetricCatalogue(
        [NORMATIVE_CATALOGUE, SUPPLEMENTARY_CATALOGUE, SUBSTITUTE_CATALOGUE],
        concept_groups=load_finance_concept_groups(),
    )
    resolver = FactBackedPeriodResolver(filings, facts)
    calculations: InMemoryCalculationRepository | PostgresCalculationRepository = (
        PostgresCalculationRepository(database)
        if database is not None
        else InMemoryCalculationRepository()
    )
    engine = DeterministicCalculationEngine(
        catalogue=metrics,
        resolver=resolver,
        selector=selector,
        facts=facts,
        registry=filings,
        repository=calculations,
        clock=clock,
    )
    standard_metrics = StandardMetrics(engine, metrics)

    # --- providers, indexing and retrieval -------------------------------------------------------
    chat = overrides.chat or build_chat_model(settings)
    embedder: QueryEmbedder | None = overrides.embedder or build_embedder(settings)
    vector_store = _vector_store(settings, overrides)
    for resource in (chat, embedder, vector_store):
        close = getattr(resource, "close", None)
        if callable(close):
            closers.append(close)
    url_index = ChunkUrlIndex()
    directory = _CatalogueDirectory(catalogue)
    index_service: IndexServiceImpl | None = None
    retriever: HybridRetrieverImpl | None = None
    missing_retrieval = [
        reason
        for reason, absent in (
            ("the retrieval index service is not configured", vector_store is None),
            ("the embedding service is not configured", embedder is None),
            (
                "the dense-unit layout has not been approved (CII_DENSE_LAYOUT)",
                settings.dense_layout is None,
            ),
        )
        if absent
    ]
    if missing_retrieval:
        unavailable["retrieval"] = "Retrieval is unavailable: " + "; ".join(missing_retrieval) + "."
    else:
        assert vector_store is not None and embedder is not None
        assert settings.dense_layout is not None
        index_repo: InMemoryIndexRepository | PostgresIndexRepository = (
            PostgresIndexRepository(database) if database is not None else InMemoryIndexRepository()
        )
        index_service = IndexServiceImpl(
            repo=index_repo,
            store=vector_store,
            embedder=embedder,
            planner=planner,
            chunks=documents,
            texts=chunk_texts,
            filings=filings,
            links=filings,
            artifacts=artifacts,
            urls=urls,
            clock=clock,
            config=IndexingConfig(
                layout=DenseLayout(settings.dense_layout),
                preprocessing_version=PREPROCESSING_VERSION,
                serializer_version=SERIALIZER_VERSION,
                planner_version=PLANNER_VERSION,
                tokenizer_id=token_counter.tokenizer_id if token_counter is not None else None,
                token_budget=settings.dense_unit_token_budget,
                generation=DENSE_GENERATION,
            ),
        )
        retriever = HybridRetrieverImpl(
            index_service=index_service,
            store=vector_store,
            embedder=embedder,
            filings=filings,
            directory=directory,
            url_index=url_index,
        )

    # --- research agent ----------------------------------------------------------------------------
    query_runs: InMemoryQueryRunRepository | PostgresQueryRunRepository = (
        PostgresQueryRunRepository(database)
        if database is not None
        else InMemoryQueryRunRepository()
    )
    run_query = QueryRunQueryImpl(query_runs, catalogue=catalogue)
    agent: ResearchAgentImpl | None = None
    missing_agent = [
        reason
        for reason, absent in (
            ("the chat service is not configured", chat is None),
            ("retrieval is unavailable", retriever is None),
            (
                "the chat model's context window is not measured (CII_IIT_CHAT_MAX_CONTEXT_TOKENS)",
                settings.iit_chat_max_context_tokens is None,
            ),
        )
        if absent
    ]
    if missing_agent:
        unavailable["research"] = "Research chat is unavailable: " + "; ".join(missing_agent) + "."
    else:
        assert chat is not None and retriever is not None
        canary = "CII-CANARY-" + secrets.token_hex(16)
        prompts = PromptLibrary()
        capabilities = _capabilities(settings)
        registrants = _registrant_directory(catalogue)
        config = AgentConfig(canary_token=canary)
        agent = ResearchAgentImpl(
            chat=chat,
            catalogue=catalogue,
            registry=filings,
            retriever=retriever,
            engine=engine,
            metrics=metrics,
            citation_builder=CitationBuilderImpl(
                filings=filings, url_index=url_index, directory=directory
            ),
            citation_validator=CitationValidatorImpl(filings=filings, chunks=documents),
            input_guard=InputGuardImpl(),
            scope_policy=RulesScopePolicy(
                classifier=LlmScopeClassifier(
                    chat, prompts=prompts, capabilities=capabilities, clock=clock, config=config
                )
            ),
            sanitizer=EvidenceSanitizerImpl(),
            output_guard=OutputGuardImpl(
                canary_tokens=[canary],
                secret_values=secret_values(settings),
                mention_finder=CatalogueMentionFinder(catalogue),
            ),
            registrants=registrants,
            repo=query_runs,
            capabilities=capabilities,
            clock=clock,
            facts=selector,
            periods=resolver,
            config=config,
            prompts=prompts,
            keyword_map=metrics.keyword_map(),
        )

    return Application(
        settings=settings,
        clock=clock,
        database=database,
        urls=urls,
        sec=sec,
        object_store=binding,
        filings=filings,
        artifacts=artifacts,
        catalogue_repo=catalogue_repo,
        catalogue=catalogue,
        eligibility=eligibility,
        discovery=discovery,
        availability=availability,
        facts=facts,
        selector=selector,
        metrics=metrics,
        engine=engine,
        standard_metrics=standard_metrics,
        documents=documents,
        dense_units=dense_units,
        chunk_texts=chunk_texts,
        planner=planner,
        ingestion=ingestion,
        jobs=jobs,
        job_events=job_events,
        query_runs=query_runs,
        run_query=run_query,
        chat=chat,
        embedder=embedder,
        vector_store=vector_store,
        index_service=index_service,
        retriever=retriever,
        agent=agent,
        unavailable=unavailable,
        closers=closers,
    )


def _serving_index_known(app: Application) -> bool:
    if app.index_service is None:
        return False
    try:
        app.index_service.serving_index()
    except CIIError:
        return False
    return True


class _UnavailableAgent:
    """Placeholder handed to the runner when research is unavailable; ``ask`` never reaches it."""

    def run(self, req: object, *, on_progress: object = None) -> object:
        raise ConfigurationError("research chat is not available in this deployment")


def build_container(app: Application, *, expose_docs: bool = True) -> ServiceContainer:
    """The facades of the HTTP API. Refuses to start without the session HMAC key."""
    settings = app.settings
    missing = settings.missing_session_requirements()
    if missing:
        raise ConfigurationError("The public API needs: " + ", ".join(missing))
    assert settings.session_hmac_key is not None
    advisory = VisitorAdvisory.load()
    if advisory.version != settings.api_advisory_version:
        raise ConfigurationError(
            "CII_API_ADVISORY_VERSION does not match config/visitor_advisory.v1.yaml"
        )
    session_repo: InMemorySessionRepository | PostgresSessionRepository = (
        PostgresSessionRepository(app.database)
        if app.database is not None
        else InMemorySessionRepository()
    )
    sessions = VisitorSessionService(
        session_repo,
        hmac_key=settings.session_hmac_key,
        advisory_version=advisory.version,
        ttl=timedelta(hours=settings.api_session_ttl_hours),
        clock=app.clock,
    )
    runner = ResearchRunner(
        app.agent if app.agent is not None else _UnavailableAgent(),  # type: ignore[arg-type]
        app.run_query,
        questions_per_hour=settings.api_session_questions_per_hour,
    )
    research = ResearchAppService(
        sessions, app.catalogue, runner, unavailable_reason=app.unavailable.get("research")
    )
    catalogue = CatalogueAppService(
        app.catalogue, app.availability, app.filings, app.artifacts, app.jobs, clock=app.clock
    )
    finance = FinanceAppService(
        app.engine, app.metrics, app.catalogue, summary=app.standard_metrics
    )
    status = SystemStatusService(
        ProviderConfiguration(
            chat_configured=app.chat is not None,
            embeddings_configured=app.embedder is not None,
            vector_store_configured=app.vector_store is not None,
            object_store_configured=app.object_store.configured,
            object_store_writes_authorized=app.object_store.writes_authorized,
            sec_egress_authorized=settings.sec_egress_authorized,
            serving_index_known=_serving_index_known(app),
        ),
        mode=ServiceMode.live,
        database=app.database if isinstance(app.database, SqlAlchemyDatabase) else None,
        clock=app.clock,
        serving_index=lambda: _serving_index_known(app),
        research_unavailable=app.unavailable.get("research"),
    )
    public = PublicReadService(
        app.catalogue,
        app.filings,
        app.artifacts,
        app.documents,
        app.chunk_texts,
        app.jobs,
        facts=app.facts,
        completeness=app.index_service.filing_completeness if app.index_service else None,
    )
    return ServiceContainer(
        sessions=sessions,
        advisory=advisory,
        catalogue=catalogue,
        finance=finance,
        research=research,
        status=status,
        limits=ApiLimits(
            max_request_bytes=settings.api_max_request_bytes,
            requests_per_minute=settings.api_requests_per_minute,
            trusted_proxy_hops=settings.api_trusted_proxy_hops,
            cors_origins=settings.api_cors_origins,
            limiter_secret=settings.session_hmac_key,
            questions_per_hour=settings.api_session_questions_per_hour,
        ),
        expose_docs=expose_docs,
        on_shutdown=(runner.shutdown, app.close),
        public=public,
        internal_routes_enabled=settings.api_internal_routes_enabled,
        traces=TraceAppService(app.query_runs, company_name=_company_name(app), clock=app.clock),
    )


__all__ = [
    "PREPROCESSING_VERSION",
    "Application",
    "ObjectStoreBinding",
    "Overrides",
    "UnconfiguredObjectStore",
    "build_application",
    "build_container",
    "secret_values",
]
