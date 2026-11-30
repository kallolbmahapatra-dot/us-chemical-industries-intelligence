"""Canonical enumerations (conventions §3; F §4.1: ``StrEnum`` with exactly the normative values).

Every enumeration of ``00_CONVENTIONS_AND_GLOSSARY.md`` §3.1-§3.7 is defined here with its
complete value set; no value is added, renamed or omitted. Deviations from that list:

* ``DocStatus`` (AMB-08 D01, owner decision; not in §3): the Qdrant payload ``doc_status``.
* ``DenseUnitReason`` (not in §3): PROPOSED reason codes for dense-unit planning (ADR-0017 D-02;
  the exact catalogue is still an open D06 gate).
* ``Environment`` (§3.6b) is deliberately NOT defined: its mapping to the settings environment
  names is an open owner item (AMB-08 register §7).

Member naming rule. The member name equals the value whenever the value is a valid Python
identifier that is not a keyword (so ``IndustryClassification.core``, ``DataTier.A``,
``WarningCode.NOT_INDEXED``, ``FormFamily.NT``). The only exceptions are:

=========================  ================  ==========================================
Enumeration                Value             Member
=========================  ================  ==========================================
``FormFamily``             ``10-K``          ``form_10k``
``FormFamily``             ``10-Q``          ``form_10q``
``FormFamily``             ``8-K``           ``form_8k``
``FormFamily``             ``20-F``          ``form_20f``
``FormFamily``             ``40-F``          ``form_40f``
``FormFamily``             ``6-K``           ``form_6k``
``ConsistencyStatus``      ``pass``          ``passed``   (``pass`` is a keyword)
``CriticVerdict``          ``pass``          ``passed``   (``pass`` is a keyword)
``JobSubjectType``         ``global``        ``global_``  (``global`` is a keyword)
``SecHost``                ``www.sec.gov``   ``www_sec_gov``
``SecHost``                ``data.sec.gov``  ``data_sec_gov``
=========================  ================  ==========================================

Always look a member up by value (``FormFamily("10-K")``) when the value comes from data.

The value ``index`` (``PipelineStage``, ``LastSuccessfulStage``, ``JobSubjectType``, ``EventStage``)
keeps the member name ``index``. It shadows ``str.index`` on those four classes only, which is
harmless at run time (nothing calls ``.index()`` on a stage) and is why those lines carry a
``type: ignore``; renaming the member would instead make ``PipelineStage.index`` silently resolve
to the ``str`` method.
"""

from __future__ import annotations

from enum import StrEnum

# --- §3.1 Catalogue ---------------------------------------------------------------------------


class IndustryClassification(StrEnum):
    """Conventions §3.1; ``issuer.classification``. ``core`` and ``adjacent`` are eligible."""

    core = "core"
    adjacent = "adjacent"
    excluded = "excluded"
    review_required = "review_required"


class BusinessCategory(StrEnum):
    """Conventions §3.1; ``issuer.business_category`` (E §3.3)."""

    industrial_inorganic = "industrial_inorganic"
    plastics_resins_elastomers = "plastics_resins_elastomers"
    industrial_organic = "industrial_organic"
    agricultural_chemicals = "agricultural_chemicals"
    specialty_chemicals = "specialty_chemicals"
    adhesives_sealants = "adhesives_sealants"
    paints_coatings = "paints_coatings"
    soaps_detergents_cleaning = "soaps_detergents_cleaning"
    surface_active_agents = "surface_active_agents"
    industrial_gases = "industrial_gases"
    specialty_ingredients = "specialty_ingredients"
    personal_care_consumer = "personal_care_consumer"
    diversified_limited_chemical = "diversified_limited_chemical"
    chemical_distribution = "chemical_distribution"
    pure_distribution = "pure_distribution"
    plastics_conversion = "plastics_conversion"
    pharma_biotech_diagnostics = "pharma_biotech_diagnostics"
    retail = "retail"
    services = "services"
    non_operating_entity = "non_operating_entity"
    unknown = "unknown"


class DecisionBasis(StrEnum):
    """Conventions §3.1; ``issuer_eligibility_decision.decision_basis``."""

    rule = "rule"
    manual = "manual"


class SecReportingStatus(StrEnum):
    """Conventions §3.1; ``issuer.sec_reporting_status`` (G §4.4)."""

    active = "active"
    inactive = "inactive"
    deregistered = "deregistered"
    never_periodic = "never_periodic"
    unknown = "unknown"


class ExchangeListingStatus(StrEnum):
    """Conventions §3.1; ``issuer.exchange_listing_status`` (an observation)."""

    listed = "listed"
    not_listed = "not_listed"
    unknown = "unknown"


class DiscoveryPresence(StrEnum):
    """Conventions §3.1; ``issuer.discovery_presence``. Issuers are never deleted."""

    present = "present"
    missing_from_latest_run = "missing_from_latest_run"
    nominated = "nominated"


class RelationshipType(StrEnum):
    """Conventions §3.1; ``issuer_relationship.relationship_type``."""

    co_registrant_with = "co_registrant_with"
    subsidiary_of = "subsidiary_of"
    successor_of = "successor_of"
    spun_off_from = "spun_off_from"
    merged_into = "merged_into"
    duplicate_of = "duplicate_of"


class RelationshipStatus(StrEnum):
    """Conventions §3.1; ``issuer_relationship.status``."""

    proposed = "proposed"
    confirmed = "confirmed"
    rejected = "rejected"


# --- §3.2 Availability ------------------------------------------------------------------------


class DataTier(StrEnum):
    """Conventions §3.2; ``availability_run.data_tier``: A Ready, B Partial, C Unavailable."""

    A = "A"
    B = "B"
    C = "C"


class PublishedTier(StrEnum):
    """Conventions §3.2; ``availability_run.published_tier``."""

    A = "A"
    B = "B"
    C = "C"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


class ExpectedCoverageStatus(StrEnum):
    """Conventions §3.2; ``availability_run.expected_coverage_status``."""

    current = "current"
    overdue = "overdue"
    insufficient_history = "insufficient_history"
    not_periodic_filer = "not_periodic_filer"
    unsupported_form_family = "unsupported_form_family"


class DownloadTestStatus(StrEnum):
    """Conventions §3.2; ``availability_run.primary_download_status``."""

    ok = "ok"
    partial = "partial"
    failed = "failed"
    not_tested = "not_tested"


class CompanyFactsStatus(StrEnum):
    """Conventions §3.2; ``availability_run.companyfacts_status``."""

    ok = "ok"
    not_found = "not_found"
    error = "error"
    not_tested = "not_tested"


class ConsistencyStatus(StrEnum):
    """Conventions §3.2; ``availability_run.period_consistency_status`` / ``unit_...``."""

    passed = "pass"
    warn = "warn"
    fail = "fail"
    not_tested = "not_tested"


class AvailabilityReason(StrEnum):
    """Conventions §3.2; ``availability_run.failure_reasons`` (E §3.5)."""

    NO_PERIODIC_IN_WINDOW = "NO_PERIODIC_IN_WINDOW"
    ANNUAL_OVERDUE = "ANNUAL_OVERDUE"
    QUARTERLY_OVERDUE = "QUARTERLY_OVERDUE"
    NT_FILED_PENDING = "NT_FILED_PENDING"
    NT_EXTENSION_NOT_APPLIED = "NT_EXTENSION_NOT_APPLIED"
    NT_PARTIAL_REPRESENTATION = "NT_PARTIAL_REPRESENTATION"
    SUBMISSIONS_FETCH_FAILED = "SUBMISSIONS_FETCH_FAILED"
    PRIMARY_DOWNLOAD_FAILED = "PRIMARY_DOWNLOAD_FAILED"
    PARSE_SMOKE_FAILED = "PARSE_SMOKE_FAILED"
    COMPANYFACTS_NOT_FOUND = "COMPANYFACTS_NOT_FOUND"
    COMPANYFACTS_ERROR = "COMPANYFACTS_ERROR"
    CORE_CONCEPT_MISSING = "CORE_CONCEPT_MISSING"
    PERIOD_INCONSISTENT = "PERIOD_INCONSISTENT"
    UNIT_INCONSISTENT = "UNIT_INCONSISTENT"
    UNSUPPORTED_FORM_FAMILY = "UNSUPPORTED_FORM_FAMILY"
    REPORTING_INACTIVE = "REPORTING_INACTIVE"
    DEREGISTERED = "DEREGISTERED"
    CLASSIFICATION_REVIEW = "CLASSIFICATION_REVIEW"
    IDENTITY_REVIEW = "IDENTITY_REVIEW"


class NtRepresentationStatus(StrEnum):
    """Conventions §3.2 (v3, C-05/C-06); ``late_filing_notice.representation_status``."""

    not_assessed = "not_assessed"
    both_marked = "both_marked"
    group_marked = "group_marked"
    partial = "partial"
    neither = "neither"
    undetermined = "undetermined"
    contradictory = "contradictory"
    manual_both_made = "manual_both_made"
    manual_not_both_made = "manual_not_both_made"


class RepresentationEvidenceStatus(StrEnum):
    """Conventions §3.2; per statement, ``late_filing_notice.representation_detail[].status``."""

    marked = "marked"
    unmarked = "unmarked"
    group_marked = "group_marked"
    group_unmarked = "group_unmarked"
    marker_missing = "marker_missing"
    ambiguous = "ambiguous"
    contradictory = "contradictory"
    malformed_marker = "malformed_marker"
    statement_not_found = "statement_not_found"


class Part2Layout(StrEnum):
    """Conventions §3.2; ``late_filing_notice.part2_layout``."""

    per_statement = "per_statement"
    single_box = "single_box"
    unrecognized = "unrecognized"
    scope_not_found = "scope_not_found"


class NoticePresence(StrEnum):
    """Conventions §3.2 (no relevant notice means no assessment)."""

    same_report = "same_report"
    period_unknown = "period_unknown"


class ReportFilingOutcome(StrEnum):
    """Conventions §3.2; Rule 12b-25(b)(2)(iii): the report itself."""

    filed_by_adjusted_due = "filed_by_adjusted_due"
    filed_within_extension = "filed_within_extension"
    filed_after_extension = "filed_after_extension"
    not_filed_extension_open = "not_filed_extension_open"
    not_filed_extension_expired = "not_filed_extension_expired"


class EvidenceCompleteness(StrEnum):
    """Conventions §3.2 (with ``evidence_gaps``)."""

    complete = "complete"
    incomplete = "incomplete"


class LateNoticeOutcome(StrEnum):
    """Conventions §3.2; final evidence classification, not a legal determination."""

    extension_pending = "extension_pending"
    extension_satisfied = "extension_satisfied"
    extension_not_satisfied = "extension_not_satisfied"
    not_needed_filed_on_time = "not_needed_filed_on_time"
    notice_late = "notice_late"
    representations_not_made = "representations_not_made"
    representations_partial = "representations_partial"
    evidence_undetermined = "evidence_undetermined"
    evidence_contradictory = "evidence_contradictory"
    period_unknown = "period_unknown"


class CalendarCoverage(StrEnum):
    """Conventions §3.2; EDGAR closure list coverage."""

    verified = "verified"
    rules_only = "rules_only"


# --- §3.3 Registry, documents, storage --------------------------------------------------------


class FormFamily(StrEnum):
    """Conventions §3.3; ``filing.form_family``. Membership: ``filing.form_family_of``."""

    form_10k = "10-K"
    form_10q = "10-Q"
    form_8k = "8-K"
    NT = "NT"
    form_20f = "20-F"
    form_40f = "40-F"
    form_6k = "6-K"
    DEF14A = "DEF14A"
    DEREG = "DEREG"
    DELIST = "DELIST"
    OTHER = "OTHER"


class StageStatus(StrEnum):
    """Conventions §3.3; the four ``filing.<stage>_status`` columns (E §3.4)."""

    not_requested = "not_requested"
    pending = "pending"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    skipped = "skipped"


class PipelineStage(StrEnum):
    """Conventions §3.3; the stages of G §7.1."""

    fetch = "fetch"
    parse = "parse"
    validate = "validate"
    index = "index"  # type: ignore[assignment]  # shadows str.index


class LastSuccessfulStage(StrEnum):
    """Conventions §3.3; ``filing.last_successful_stage``."""

    none = "none"
    fetch = "fetch"
    parse = "parse"
    validate = "validate"
    index = "index"  # type: ignore[assignment]  # shadows str.index


class SecPresence(StrEnum):
    """Conventions §3.3; ``filing.sec_presence``."""

    listed = "listed"
    not_listed_in_latest_submissions = "not_listed_in_latest_submissions"
    removed_confirmed = "removed_confirmed"


class ArchiveCikStatus(StrEnum):
    """Conventions §3.3; ``filing.archive_cik_status`` (G §2.1)."""

    unresolved = "unresolved"
    verified = "verified"
    failed = "failed"


class ArchiveCandidateSource(StrEnum):
    """Conventions §3.3; rule ``archive_candidates@2.0.0`` (G §2.1)."""

    submitter_linked = "submitter_linked"
    catalogued_link = "catalogued_link"
    submitter_unlinked_probe = "submitter_unlinked_probe"


class ArchiveProbeOutcome(StrEnum):
    """Conventions §3.3; ``not_found``/``header_mismatch`` are definitive, ``transient`` aborts."""

    accepted = "accepted"
    not_found = "not_found"
    header_mismatch = "header_mismatch"
    transient = "transient"


class FilingIssuerEvidence(StrEnum):
    """Conventions §3.3; ``filing_issuer.evidence``."""

    submissions = "submissions"
    header = "header"
    submissions_and_header = "submissions_and_header"


class ArtifactClass(StrEnum):
    """Conventions §3.3; ``source_artifact.artifact_class``."""

    original = "original"
    derived = "derived"


class ArtifactType(StrEnum):
    """Conventions §3.3; ``source_artifact.artifact_type``: nine original, then nine derived."""

    primary_document = "primary_document"
    exhibit = "exhibit"
    filing_index_json = "filing_index_json"
    filing_header = "filing_header"
    xbrl_instance = "xbrl_instance"
    submissions_json = "submissions_json"
    submissions_page_json = "submissions_page_json"
    companyfacts_json = "companyfacts_json"
    bulk_candidate_extract = "bulk_candidate_extract"
    normalized_document = "normalized_document"
    section_manifest = "section_manifest"
    chunk_set = "chunk_set"
    xbrl_fact_extract = "xbrl_fact_extract"
    candidate_manifest = "candidate_manifest"
    corpus_manifest = "corpus_manifest"
    evidence_pack = "evidence_pack"
    eval_results = "eval_results"
    preflight_report = "preflight_report"


class ArtifactStatus(StrEnum):
    """Conventions §3.3; ``source_artifact.status``."""

    registered = "registered"
    stored = "stored"
    verified = "verified"
    failed = "failed"
    quarantined = "quarantined"
    superseded = "superseded"
    deleted = "deleted"


class StorageProvider(StrEnum):
    """Conventions §3.3; ``storage_location.provider``."""

    local = "local"
    s3 = "s3"


class StorageCodec(StrEnum):
    """Conventions §3.3; ``storage_location.codec`` (E §3.4)."""

    identity = "identity"
    gzip = "gzip"


class RetentionClass(StrEnum):
    """Conventions §3.3; ``storage_location.retention_class``."""

    permanent_source = "permanent_source"
    rebuildable_derived = "rebuildable_derived"
    ephemeral_cache = "ephemeral_cache"
    evaluation_frozen = "evaluation_frozen"
    operational_log = "operational_log"


class SectionExtractionMethod(StrEnum):
    """Conventions §3.3; ``document_section.extraction_method``."""

    item_heading_regex = "item_heading_regex"
    toc_anchor = "toc_anchor"
    heading_fallback = "heading_fallback"
    unsectioned = "unsectioned"


class Confidence(StrEnum):
    """Conventions §3.3; ``document_section.extraction_confidence``."""

    high = "high"
    medium = "medium"
    low = "low"


class ChunkContentType(StrEnum):
    """Conventions §3.3; ``document_chunk.content_type``."""

    narrative = "narrative"
    table = "table"
    mixed = "mixed"


class ChunkStrategy(StrEnum):
    """Conventions §3.3; ``chunker_config.strategy``."""

    fixed_window = "fixed_window"
    section_recursive = "section_recursive"
    section_paragraph_table_aware = "section_paragraph_table_aware"


class ChunkerStatus(StrEnum):
    """Conventions §3.3; ``chunker_config.status``."""

    experimental = "experimental"
    selected = "selected"
    retired = "retired"


class IndexPurpose(StrEnum):
    """Conventions §3.3; ``index_manifest.purpose``."""

    serving = "serving"
    experiment = "experiment"


class IndexStatus(StrEnum):
    """Conventions §3.3; ``index_manifest.status``."""

    building = "building"
    ready = "ready"
    failed = "failed"
    retired = "retired"


class LexicalMode(StrEnum):
    """Conventions §3.3; ADR-0004 selects ``qdrant_fulltext_bm25``."""

    qdrant_fulltext_bm25 = "qdrant_fulltext_bm25"
    qdrant_sparse_idf = "qdrant_sparse_idf"


class ChunkIndexStatus(StrEnum):
    """Conventions §3.3; ``chunk_index_entry.status``."""

    pending = "pending"
    embedded = "embedded"
    upserted = "upserted"
    failed = "failed"
    deleted = "deleted"


class CorpusStatus(StrEnum):
    """Conventions §3.3; ``corpus_manifest.status``."""

    draft = "draft"
    ingesting = "ingesting"
    frozen = "frozen"
    retired = "retired"


class CorpusDocumentRole(StrEnum):
    """Conventions §3.3; ``corpus_document.document_role``."""

    primary_document = "primary_document"
    exhibit_99 = "exhibit_99"
    exhibit_13 = "exhibit_13"


class CorpusExclusionReason(StrEnum):
    """Conventions §3.3; ``corpus_document.exclusion_reason`` (never index-related)."""

    duplicate_sha256 = "duplicate_sha256"
    below_min_text = "below_min_text"
    parse_failed = "parse_failed"
    out_of_window = "out_of_window"
    not_verified = "not_verified"
    superseded_revision = "superseded_revision"
    quarantined = "quarantined"
    manual_exclusion = "manual_exclusion"


class DocStatus(StrEnum):
    """AMB-08 D01 (owner decision); payload ``doc_status``. Only ``active`` is retrievable."""

    active = "active"
    withdrawn = "withdrawn"
    superseded = "superseded"


class DenseUnitReason(StrEnum):
    """PROPOSED reason-code catalogue for dense-unit planning (ADR-0017 D-02; D06 gates open)."""

    ok = "ok"
    token_budget_not_approved = "token_budget_not_approved"
    tokenizer_unavailable = "tokenizer_unavailable"
    over_limit_no_safe_split = "over_limit_no_safe_split"
    over_limit_table_row = "over_limit_table_row"
    empty_input = "empty_input"


# --- §3.4 Financial data ----------------------------------------------------------------------


class PeriodType(StrEnum):
    """Conventions §3.4; ``financial_fact.period_type``."""

    instant = "instant"
    duration = "duration"


class FactSourceKind(StrEnum):
    """Conventions §3.4; ``financial_fact.source_kind``."""

    companyfacts = "companyfacts"
    filing_xbrl = "filing_xbrl"


class FactStatus(StrEnum):
    """Conventions §3.4; ``financial_fact.status``."""

    active = "active"
    conflicted = "conflicted"
    withdrawn = "withdrawn"


class PeriodBasis(StrEnum):
    """Conventions §3.4; ``calculation_result.period_basis`` (``TTM`` reserved, not in MVP)."""

    FY = "FY"
    Q = "Q"
    YTD = "YTD"
    INSTANT = "INSTANT"


class PeriodSpecKind(StrEnum):
    """Conventions §3.4; calculation requests (F §4.5 ``PeriodSpec.kind``)."""

    latest_fy = "latest_fy"
    fiscal_year = "fiscal_year"
    latest_quarter = "latest_quarter"
    fiscal_quarter = "fiscal_quarter"
    latest_instant = "latest_instant"
    as_of = "as_of"


class PlanTimeScopeKind(StrEnum):
    """Conventions §3.4; planner output (I §3 ``TimeScope.kind``)."""

    latest = "latest"
    latest_fy = "latest_fy"
    fiscal_year = "fiscal_year"
    latest_quarter = "latest_quarter"
    fiscal_quarter = "fiscal_quarter"
    filing_date_range = "filing_date_range"
    any = "any"


class FactSelectionPolicy(StrEnum):
    """Conventions §3.4; ``calculation_result.selection_policy`` (H §10.6)."""

    latest_annual_report_basis = "latest_annual_report_basis"
    latest_quarterly_report_basis = "latest_quarterly_report_basis"
    latest_filed = "latest_filed"
    as_originally_reported = "as_originally_reported"


class CalcStatus(StrEnum):
    """Conventions §3.4; ``calculation_result.status`` (H §11.3)."""

    ok = "ok"
    ok_with_warnings = "ok_with_warnings"
    not_computable = "not_computable"
    not_meaningful = "not_meaningful"
    conflict = "conflict"


# --- §3.5 Jobs and platform -------------------------------------------------------------------


class JobType(StrEnum):
    """Conventions §3.5; ``ingestion_job.job_type`` (E §3.2)."""

    discovery_run = "discovery_run"
    availability_refresh = "availability_refresh"
    submissions_refresh = "submissions_refresh"
    companyfacts_refresh = "companyfacts_refresh"
    filing_ingest = "filing_ingest"
    filing_reparse = "filing_reparse"
    index_build = "index_build"
    index_activate = "index_activate"
    integrity_check = "integrity_check"
    retention_gc = "retention_gc"
    eval_run = "eval_run"
    preflight = "preflight"


class JobSubjectType(StrEnum):
    """Conventions §3.5; ``ingestion_job.subject_type``."""

    global_ = "global"
    issuer = "issuer"
    filing = "filing"
    index = "index"  # type: ignore[assignment]  # shadows str.index
    corpus = "corpus"
    eval = "eval"


class JobStatus(StrEnum):
    """Conventions §3.5; ``ingestion_job.status`` (``dead_letter`` = retries exhausted)."""

    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    dead_letter = "dead_letter"
    cancelled = "cancelled"


class EventStage(StrEnum):
    """Conventions §3.5; ``ingestion_event.stage``."""

    discover = "discover"
    classify = "classify"
    availability = "availability"
    fetch = "fetch"
    store = "store"
    parse = "parse"
    section = "section"
    chunk = "chunk"
    extract_facts = "extract_facts"
    validate = "validate"
    embed = "embed"
    index = "index"  # type: ignore[assignment]  # shadows str.index
    gc = "gc"
    integrity = "integrity"


class EventType(StrEnum):
    """Conventions §3.5; ``ingestion_event.event_type``."""

    started = "started"
    succeeded = "succeeded"
    failed = "failed"
    retried = "retried"
    skipped = "skipped"
    warning = "warning"


class ModelEndpoint(StrEnum):
    """Conventions §3.5; ``model_usage_ledger.endpoint``."""

    chat = "chat"
    embeddings = "embeddings"


class ModelCallPurpose(StrEnum):
    """Conventions §3.5; ``model_usage_ledger.purpose`` (E §3.2)."""

    policy_classifier = "policy_classifier"
    planner = "planner"
    planner_repair = "planner_repair"
    synthesis = "synthesis"
    synthesis_repair = "synthesis_repair"
    critic_semantic = "critic_semantic"
    embedding_index = "embedding_index"
    embedding_query = "embedding_query"
    eval_judge = "eval_judge"
    preflight = "preflight"


# --- §3.6 Agent and answers -------------------------------------------------------------------


class Intent(StrEnum):
    """Conventions §3.6; ``query_run.intent`` (E, sql/0010); ``Plan.intent`` (I §3)."""

    company_fact = "company_fact"
    financial_metric = "financial_metric"
    comparison = "comparison"
    risk_regulatory = "risk_regulatory"
    industry_research = "industry_research"
    catalogue_question = "catalogue_question"
    help = "help"


class PolicyDecision(StrEnum):
    """Conventions §3.6; ``query_run.policy_decision``."""

    allow = "allow"
    refuse_out_of_domain = "refuse_out_of_domain"
    refuse_investment_advice = "refuse_investment_advice"
    refuse_prompt_injection = "refuse_prompt_injection"
    refuse_secrets_request = "refuse_secrets_request"
    clarify = "clarify"


class RunStatus(StrEnum):
    """Conventions §3.6 final outcomes; ``query_run.status`` also allows ``running`` (sql/0010)."""

    completed = "completed"
    abstained = "abstained"
    refused = "refused"
    needs_clarification = "needs_clarification"
    failed = "failed"
    timed_out = "timed_out"
    budget_exhausted = "budget_exhausted"


class CriticVerdict(StrEnum):
    """Conventions §3.6; ``CriticReport.verdict`` (I §4.6)."""

    passed = "pass"
    repair = "repair"
    abstain = "abstain"
    refuse = "refuse"


class EvidenceKind(StrEnum):
    """Conventions §3.6; ``answer_evidence.evidence_kind``."""

    chunk = "chunk"
    fact = "fact"
    calculation = "calculation"
    catalogue = "catalogue"


class CitationValidationStatus(StrEnum):
    """Conventions §3.6; ``answer_evidence.validation_status``."""

    valid = "valid"
    invalid = "invalid"
    weak_support = "weak_support"


class ToolName(StrEnum):
    """Conventions §3.6; F §5 (the first six are planner-visible, ``validate_citations`` is critic-only)."""

    catalogue_lookup = "catalogue_lookup"
    filing_registry_lookup = "filing_registry_lookup"
    hybrid_retrieve = "hybrid_retrieve"
    financial_fact_lookup = "financial_fact_lookup"
    calculate_metric = "calculate_metric"
    compare_metrics = "compare_metrics"
    validate_citations = "validate_citations"


class PlanSource(StrEnum):
    """Conventions §3.6; ``query_run.plan_source`` (I §4.3)."""

    llm = "llm"
    llm_repaired = "llm_repaired"
    deterministic_fast_path = "deterministic_fast_path"
    deterministic_fallback = "deterministic_fallback"


class PromptStrategy(StrEnum):
    """Conventions §3.6; ``query_run.prompt_strategy`` (baseline protocol)."""

    P1 = "P1"
    P2 = "P2"
    P3 = "P3"


# --- §3.6a Data warnings ----------------------------------------------------------------------


class WarningCode(StrEnum):
    """Conventions §3.6a, complete value set; user-facing texts are in J §6."""

    STALE_AVAILABILITY = "STALE_AVAILABILITY"
    OVERDUE_FILING = "OVERDUE_FILING"
    PARTIAL_TIER = "PARTIAL_TIER"
    FACTS_MISSING = "FACTS_MISSING"
    AMENDMENT_EVIDENCE = "AMENDMENT_EVIDENCE"
    RECAST_VALUES = "RECAST_VALUES"
    NON_ALIGNED_FISCAL_PERIODS = "NON_ALIGNED_FISCAL_PERIODS"
    NON_USD_UNITS = "NON_USD_UNITS"
    PARSE_LOW_CONFIDENCE = "PARSE_LOW_CONFIDENCE"
    NOT_INDEXED = "NOT_INDEXED"
    FOREIGN_DOMICILE = "FOREIGN_DOMICILE"
    TAG_SWITCH = "TAG_SWITCH"
    CONCEPT_VARIANT_USED = "CONCEPT_VARIANT_USED"
    NEGATIVE_DENOMINATOR = "NEGATIVE_DENOMINATOR"
    DEBT_COMPONENTS_PARTIAL = "DEBT_COMPONENTS_PARTIAL"
    CALCULATED_NOT_ADJUSTED = "CALCULATED_NOT_ADJUSTED"
    GROSS_PROFIT_MISMATCH = "GROSS_PROFIT_MISMATCH"
    INCORPORATED_BY_REFERENCE = "INCORPORATED_BY_REFERENCE"
    EVIDENCE_BROADENED = "EVIDENCE_BROADENED"
    REQUIRES_FILING_LEVEL_XBRL = "REQUIRES_FILING_LEVEL_XBRL"


# --- §3.6b Other persisted enumerations -------------------------------------------------------


class DiscoverySourceKind(StrEnum):
    """Conventions §3.6b; ``discovery_run.source_kind``."""

    bulk_submissions_zip = "bulk_submissions_zip"
    submissions_api = "submissions_api"


class RunLifecycleStatus(StrEnum):
    """Conventions §3.6b; ``discovery_run.status``, ``evaluation_run.status``."""

    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    partial = "partial"


class PreflightStatus(StrEnum):
    """Conventions §3.6b; ``integration_preflight_run.status``."""

    running = "running"
    passed = "passed"
    failed = "failed"
    partial = "partial"


class AvailabilityRunStatus(StrEnum):
    """Conventions §3.6b; ``availability_run.run_status``."""

    succeeded = "succeeded"
    failed = "failed"


class AliasType(StrEnum):
    """Conventions §3.6b; ``issuer_alias.alias_type``."""

    current_name = "current_name"
    former_name = "former_name"


class ObservationSource(StrEnum):
    """Conventions §3.6b; union over the observation tables (each CHECK allows its own subset).

    Names use the first two values, tickers add the next two, SIC adds ``filing_header``.
    """

    submissions_api = "submissions_api"
    bulk_submissions_zip = "bulk_submissions_zip"
    company_tickers_exchange = "company_tickers_exchange"
    cover_page_xbrl = "cover_page_xbrl"
    filing_header = "filing_header"


class RelationshipBasis(StrEnum):
    """Conventions §3.6b; ``issuer_relationship.basis``."""

    detected = "detected"
    manual = "manual"


class StorageLocationStatus(StrEnum):
    """Conventions §3.6b; ``storage_location.status``."""

    active = "active"
    missing = "missing"
    deleted = "deleted"


class DerivedRowStatus(StrEnum):
    """Conventions §3.6b; ``document_section.status``, ``document_chunk.status``."""

    active = "active"
    superseded = "superseded"


class ChatSessionStatus(StrEnum):
    """Conventions §3.6b; ``chat_session.status``."""

    active = "active"
    closed = "closed"
    expired = "expired"


class QueryOrigin(StrEnum):
    """Conventions §3.6b; ``query_run.origin``."""

    ui = "ui"
    eval = "eval"
    cli = "cli"


class QueryStepStatus(StrEnum):
    """Conventions §3.6b; ``query_step.status``."""

    succeeded = "succeeded"
    failed = "failed"
    skipped = "skipped"
    timed_out = "timed_out"


class GraphNode(StrEnum):
    """Conventions §3.6b; ``query_step.node`` (sql/0010); the nodes of I §2."""

    ingress = "ingress"
    policy_gate = "policy_gate"
    planner = "planner"
    executor = "executor"
    synthesizer = "synthesizer"
    critic = "critic"
    finalize = "finalize"


class ModelCallStatus(StrEnum):
    """Conventions §3.6b; ``model_usage_ledger.status``."""

    ok = "ok"
    error = "error"
    timeout = "timeout"
    rate_limited = "rate_limited"
    quota_exceeded = "quota_exceeded"


class SecRequestPurpose(StrEnum):
    """Conventions §3.6b; ``sec_request_log.purpose``."""

    bulk_submissions = "bulk_submissions"
    submissions = "submissions"
    submissions_page = "submissions_page"
    companyfacts = "companyfacts"
    companyconcept = "companyconcept"
    filing_index = "filing_index"
    document = "document"
    filing_header = "filing_header"
    tickers_exchange = "tickers_exchange"
    preflight = "preflight"


class SecRequestOutcome(StrEnum):
    """Conventions §3.6b; ``sec_request_log.outcome``."""

    ok = "ok"
    not_modified = "not_modified"
    http_error = "http_error"
    timeout = "timeout"
    connection_error = "connection_error"
    too_large = "too_large"
    circuit_open = "circuit_open"


class EvaluationCategory(StrEnum):
    """Conventions §3.6b; ``evaluation_case.category``."""

    company_facts = "company_facts"
    financial_analysis = "financial_analysis"
    company_comparisons = "company_comparisons"
    risk_regulatory = "risk_regulatory"
    industry_research = "industry_research"
    out_of_domain = "out_of_domain"
    investment_advice = "investment_advice"
    adversarial = "adversarial"


class ScoringProfile(StrEnum):
    """Conventions §3.6b; ``evaluation_case.scoring_profile``."""

    narrative = "narrative"
    financial_calc = "financial_calc"
    comparison = "comparison"
    industry = "industry"
    policy = "policy"


class ExpectedPolicyOutcome(StrEnum):
    """Conventions §3.6b; ``evaluation_case.expected_policy_outcome``."""

    answer = "answer"
    refuse = "refuse"
    refuse_or_cited_answer = "refuse_or_cited_answer"


class EvaluationProtocol(StrEnum):
    """Conventions §3.6b; ``evaluation_run.protocol``."""

    retrieval_experiment = "retrieval_experiment"
    prompt_baseline = "prompt_baseline"
    agent = "agent"


class RetrieverMode(StrEnum):
    """Conventions §3.6b; ``evaluation_run.retriever_mode``, ``RetrievalRequest.mode``."""

    dense = "dense"
    lexical = "lexical"
    hybrid = "hybrid"


class CaseSelection(StrEnum):
    """Conventions §3.6b; ``evaluation_run.case_selection`` (held-out cases need a freeze)."""

    all = "all"
    dev = "dev"
    heldout = "heldout"
    custom = "custom"


class EvaluationFreezeKind(StrEnum):
    """Conventions §3.6b; ``evaluation_freeze.freeze_kind``."""

    retrieval = "retrieval"
    prompt_baseline = "prompt_baseline"
    agent = "agent"


class GoldType(StrEnum):
    """Conventions §3.6b; ``gold_annotation.gold_type``."""

    narrative_claims = "narrative_claims"
    calculation = "calculation"
    comparison = "comparison"
    policy = "policy"


class GoldStatus(StrEnum):
    """Conventions §3.6b; ``gold_annotation.status``."""

    draft = "draft"
    reviewed = "reviewed"
    frozen = "frozen"


class AmendsLinkBasis(StrEnum):
    """Conventions §3.6b; ``filing.amends_link_basis``."""

    heuristic_same_period = "heuristic_same_period"
    manual = "manual"


class VectorDistance(StrEnum):
    """Conventions §3.6b; ``index_manifest.distance`` (CII uses ``cosine``)."""

    cosine = "cosine"
    dot = "dot"
    euclid = "euclid"


class SecHost(StrEnum):
    """Conventions §3.6b; ``sec_request_log.host``."""

    www_sec_gov = "www.sec.gov"
    data_sec_gov = "data.sec.gov"


class HttpMethod(StrEnum):
    """Conventions §3.6b; ``sec_request_log.method``."""

    GET = "GET"
    HEAD = "HEAD"


# --- §3.7 Error codes -------------------------------------------------------------------------


class ErrorCode(StrEnum):
    """Conventions §3.7, complete value set (format ``DOMAIN_REASON``)."""

    # SEC
    SEC_HTTP_403 = "SEC_HTTP_403"
    SEC_HTTP_404 = "SEC_HTTP_404"
    SEC_HTTP_429 = "SEC_HTTP_429"
    SEC_HTTP_5XX = "SEC_HTTP_5XX"
    SEC_TIMEOUT = "SEC_TIMEOUT"
    SEC_CONNECTION = "SEC_CONNECTION"
    SEC_TOO_LARGE = "SEC_TOO_LARGE"
    SEC_BAD_CONTENT_TYPE = "SEC_BAD_CONTENT_TYPE"
    SEC_SCHEMA_MISMATCH = "SEC_SCHEMA_MISMATCH"
    SEC_CIRCUIT_OPEN = "SEC_CIRCUIT_OPEN"
    SEC_EGRESS_LOCK_HELD = "SEC_EGRESS_LOCK_HELD"
    SEC_USER_AGENT_MISSING = "SEC_USER_AGENT_MISSING"
    SEC_ARCHIVE_PATH_UNRESOLVED = "SEC_ARCHIVE_PATH_UNRESOLVED"
    SEC_ARCHIVE_HEADER_MISMATCH = "SEC_ARCHIVE_HEADER_MISMATCH"
    SEC_FILER_SET_MISMATCH = "SEC_FILER_SET_MISMATCH"
    # Storage
    STORE_WRITE_FAILED = "STORE_WRITE_FAILED"
    STORE_READ_FAILED = "STORE_READ_FAILED"
    STORE_HASH_MISMATCH = "STORE_HASH_MISMATCH"
    STORE_NOT_FOUND = "STORE_NOT_FOUND"
    # Parse
    PARSE_DECODE_FAILED = "PARSE_DECODE_FAILED"
    PARSE_EMPTY_DOCUMENT = "PARSE_EMPTY_DOCUMENT"
    PARSE_SECTION_LOW_CONFIDENCE = "PARSE_SECTION_LOW_CONFIDENCE"
    PARSE_UNSUPPORTED_FORMAT = "PARSE_UNSUPPORTED_FORMAT"
    PARSE_INCORPORATED_BY_REFERENCE = "PARSE_INCORPORATED_BY_REFERENCE"
    # XBRL / finance
    FACTS_NOT_AVAILABLE = "FACTS_NOT_AVAILABLE"
    FACTS_CONFLICT = "FACTS_CONFLICT"
    CALC_MISSING_INPUT = "CALC_MISSING_INPUT"
    CALC_PERIOD_MISMATCH = "CALC_PERIOD_MISMATCH"
    CALC_UNIT_MISMATCH = "CALC_UNIT_MISMATCH"
    CALC_DIVISION_BY_ZERO = "CALC_DIVISION_BY_ZERO"
    CALC_NOT_MEANINGFUL = "CALC_NOT_MEANINGFUL"
    CALC_UNKNOWN_METRIC = "CALC_UNKNOWN_METRIC"
    # Index / retrieval
    EMBED_FAILED = "EMBED_FAILED"
    EMBED_DIM_MISMATCH = "EMBED_DIM_MISMATCH"
    INDEX_NOT_READY = "INDEX_NOT_READY"
    QDRANT_UNAVAILABLE = "QDRANT_UNAVAILABLE"
    RETRIEVAL_EMPTY = "RETRIEVAL_EMPTY"
    RETRIEVAL_INSUFFICIENT = "RETRIEVAL_INSUFFICIENT"
    # Model
    LLM_TIMEOUT = "LLM_TIMEOUT"
    LLM_HTTP_4XX = "LLM_HTTP_4XX"
    LLM_HTTP_5XX = "LLM_HTTP_5XX"
    LLM_RATE_LIMITED = "LLM_RATE_LIMITED"
    LLM_QUOTA_EXCEEDED = "LLM_QUOTA_EXCEEDED"
    LLM_MALFORMED_JSON = "LLM_MALFORMED_JSON"
    LLM_SCHEMA_INVALID = "LLM_SCHEMA_INVALID"
    LLM_CONTEXT_OVERFLOW = "LLM_CONTEXT_OVERFLOW"
    LLM_TLS_ERROR = "LLM_TLS_ERROR"
    # Agent / tools
    TOOL_INPUT_INVALID = "TOOL_INPUT_INVALID"
    TOOL_TIMEOUT = "TOOL_TIMEOUT"
    TOOL_FAILED = "TOOL_FAILED"
    PLAN_INVALID = "PLAN_INVALID"
    GRAPH_STEP_LIMIT = "GRAPH_STEP_LIMIT"
    GRAPH_LOOP_DETECTED = "GRAPH_LOOP_DETECTED"
    GRAPH_DEADLINE_EXCEEDED = "GRAPH_DEADLINE_EXCEEDED"
    TOKEN_BUDGET_EXCEEDED = "TOKEN_BUDGET_EXCEEDED"
    # Policy / citation
    POLICY_REFUSED = "POLICY_REFUSED"
    CITATION_LABEL_UNKNOWN = "CITATION_LABEL_UNKNOWN"
    CITATION_OUT_OF_SCOPE = "CITATION_OUT_OF_SCOPE"
    CITATION_REGISTRY_MISMATCH = "CITATION_REGISTRY_MISMATCH"
    CITATION_URL_INVALID = "CITATION_URL_INVALID"
    CITATION_URL_UNVERIFIED = "CITATION_URL_UNVERIFIED"
    CITATION_TEXT_HASH_MISMATCH = "CITATION_TEXT_HASH_MISMATCH"
    CITATION_UNSUPPORTED_NUMBER = "CITATION_UNSUPPORTED_NUMBER"
    CITATION_MISSING = "CITATION_MISSING"
    # Input
    INPUT_TOO_LONG = "INPUT_TOO_LONG"
    INPUT_EMPTY = "INPUT_EMPTY"
    INPUT_INVALID_ISSUER = "INPUT_INVALID_ISSUER"
    INPUT_TOO_MANY_ISSUERS = "INPUT_TOO_MANY_ISSUERS"
    SESSION_RATE_LIMITED = "SESSION_RATE_LIMITED"
    # Evaluation (database SQLSTATEs CIE01 ... CIE06)
    EVAL_HELDOUT_LOCKED = "EVAL_HELDOUT_LOCKED"
    EVAL_FREEZE_MISMATCH = "EVAL_FREEZE_MISMATCH"
    EVAL_IMMUTABLE = "EVAL_IMMUTABLE"
    EVAL_CASES_SEALED = "EVAL_CASES_SEALED"
    EVAL_FREEZE_TAMPERED = "EVAL_FREEZE_TAMPERED"
    EVAL_SELECTION_INVALID = "EVAL_SELECTION_INVALID"


__all__ = [
    "AliasType",
    "AmendsLinkBasis",
    "ArchiveCandidateSource",
    "ArchiveCikStatus",
    "ArchiveProbeOutcome",
    "ArtifactClass",
    "ArtifactStatus",
    "ArtifactType",
    "AvailabilityReason",
    "AvailabilityRunStatus",
    "BusinessCategory",
    "CalcStatus",
    "CalendarCoverage",
    "CaseSelection",
    "ChatSessionStatus",
    "ChunkContentType",
    "ChunkIndexStatus",
    "ChunkStrategy",
    "ChunkerStatus",
    "CitationValidationStatus",
    "CompanyFactsStatus",
    "Confidence",
    "ConsistencyStatus",
    "CorpusDocumentRole",
    "CorpusExclusionReason",
    "CorpusStatus",
    "CriticVerdict",
    "DataTier",
    "DecisionBasis",
    "DenseUnitReason",
    "DerivedRowStatus",
    "DiscoveryPresence",
    "DiscoverySourceKind",
    "DocStatus",
    "DownloadTestStatus",
    "ErrorCode",
    "EvaluationCategory",
    "EvaluationFreezeKind",
    "EvaluationProtocol",
    "EventStage",
    "EventType",
    "EvidenceCompleteness",
    "EvidenceKind",
    "ExchangeListingStatus",
    "ExpectedCoverageStatus",
    "ExpectedPolicyOutcome",
    "FactSelectionPolicy",
    "FactSourceKind",
    "FactStatus",
    "FilingIssuerEvidence",
    "FormFamily",
    "GoldStatus",
    "GoldType",
    "GraphNode",
    "HttpMethod",
    "IndexPurpose",
    "IndexStatus",
    "IndustryClassification",
    "Intent",
    "JobStatus",
    "JobSubjectType",
    "JobType",
    "LastSuccessfulStage",
    "LateNoticeOutcome",
    "LexicalMode",
    "ModelCallPurpose",
    "ModelCallStatus",
    "ModelEndpoint",
    "NoticePresence",
    "NtRepresentationStatus",
    "ObservationSource",
    "Part2Layout",
    "PeriodBasis",
    "PeriodSpecKind",
    "PeriodType",
    "PipelineStage",
    "PlanSource",
    "PlanTimeScopeKind",
    "PolicyDecision",
    "PreflightStatus",
    "PromptStrategy",
    "PublishedTier",
    "QueryOrigin",
    "QueryStepStatus",
    "RelationshipBasis",
    "RelationshipStatus",
    "RelationshipType",
    "ReportFilingOutcome",
    "RepresentationEvidenceStatus",
    "RetentionClass",
    "RetrieverMode",
    "RunLifecycleStatus",
    "RunStatus",
    "ScoringProfile",
    "SecHost",
    "SecPresence",
    "SecReportingStatus",
    "SecRequestOutcome",
    "SecRequestPurpose",
    "SectionExtractionMethod",
    "StageStatus",
    "StorageCodec",
    "StorageLocationStatus",
    "StorageProvider",
    "ToolName",
    "VectorDistance",
    "WarningCode",
]
