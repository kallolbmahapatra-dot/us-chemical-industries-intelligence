"""Canonical enumerations (conventions §3). Value strings are normative.

UI-01 implements the enumerations the research workspace needs. Values are copied exactly from
`architecture-design/v0.9.3/00_CONVENTIONS_AND_GLOSSARY.md`; `tests/unit/test_contracts.py` checks them
against that document so drift is caught.
"""

from __future__ import annotations

from enum import StrEnum


# ---- §3.1 Catalogue -------------------------------------------------------------------------------
class IndustryClassification(StrEnum):
    CORE = "core"
    ADJACENT = "adjacent"
    EXCLUDED = "excluded"
    REVIEW_REQUIRED = "review_required"


class BusinessCategory(StrEnum):
    INDUSTRIAL_INORGANIC = "industrial_inorganic"
    PLASTICS_RESINS_ELASTOMERS = "plastics_resins_elastomers"
    INDUSTRIAL_ORGANIC = "industrial_organic"
    AGRICULTURAL_CHEMICALS = "agricultural_chemicals"
    SPECIALTY_CHEMICALS = "specialty_chemicals"
    ADHESIVES_SEALANTS = "adhesives_sealants"
    PAINTS_COATINGS = "paints_coatings"
    SOAPS_DETERGENTS_CLEANING = "soaps_detergents_cleaning"
    SURFACE_ACTIVE_AGENTS = "surface_active_agents"
    INDUSTRIAL_GASES = "industrial_gases"
    SPECIALTY_INGREDIENTS = "specialty_ingredients"
    PERSONAL_CARE_CONSUMER = "personal_care_consumer"
    DIVERSIFIED_LIMITED_CHEMICAL = "diversified_limited_chemical"
    CHEMICAL_DISTRIBUTION = "chemical_distribution"
    PURE_DISTRIBUTION = "pure_distribution"
    PLASTICS_CONVERSION = "plastics_conversion"
    PHARMA_BIOTECH_DIAGNOSTICS = "pharma_biotech_diagnostics"
    RETAIL = "retail"
    SERVICES = "services"
    NON_OPERATING_ENTITY = "non_operating_entity"
    UNKNOWN = "unknown"


class DecisionBasis(StrEnum):
    RULE = "rule"
    MANUAL = "manual"


class SecReportingStatus(StrEnum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    DEREGISTERED = "deregistered"
    NEVER_PERIODIC = "never_periodic"
    UNKNOWN = "unknown"


class ExchangeListingStatus(StrEnum):
    LISTED = "listed"
    NOT_LISTED = "not_listed"
    UNKNOWN = "unknown"


# ---- §3.2 Availability ----------------------------------------------------------------------------
class DataTier(StrEnum):
    A = "A"
    B = "B"
    C = "C"


class PublishedTier(StrEnum):
    A = "A"
    B = "B"
    C = "C"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


class DownloadTestStatus(StrEnum):
    OK = "ok"
    PARTIAL = "partial"
    FAILED = "failed"
    NOT_TESTED = "not_tested"


class CompanyFactsStatus(StrEnum):
    OK = "ok"
    NOT_FOUND = "not_found"
    ERROR = "error"
    NOT_TESTED = "not_tested"


class ConsistencyStatus(StrEnum):
    PASS = "pass"  # noqa: S105 — consistency status value, not a credential
    WARN = "warn"
    FAIL = "fail"
    NOT_TESTED = "not_tested"


class ExpectedCoverageStatus(StrEnum):
    CURRENT = "current"
    OVERDUE = "overdue"
    INSUFFICIENT_HISTORY = "insufficient_history"
    NOT_PERIODIC_FILER = "not_periodic_filer"
    UNSUPPORTED_FORM_FAMILY = "unsupported_form_family"


class AvailabilityReason(StrEnum):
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


# ---- §3.3 Registry, documents ---------------------------------------------------------------------
class FormFamily(StrEnum):
    TEN_K = "10-K"
    TEN_Q = "10-Q"
    EIGHT_K = "8-K"
    NT = "NT"
    TWENTY_F = "20-F"
    FORTY_F = "40-F"
    SIX_K = "6-K"
    DEF14A = "DEF14A"
    DEREG = "DEREG"
    DELIST = "DELIST"
    OTHER = "OTHER"


class StageStatus(StrEnum):
    NOT_REQUESTED = "not_requested"
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


class ArchiveCikStatus(StrEnum):
    UNRESOLVED = "unresolved"
    VERIFIED = "verified"
    FAILED = "failed"


class ArtifactType(StrEnum):
    PRIMARY_DOCUMENT = "primary_document"
    EXHIBIT = "exhibit"
    FILING_INDEX_JSON = "filing_index_json"
    FILING_HEADER = "filing_header"
    XBRL_INSTANCE = "xbrl_instance"
    SUBMISSIONS_JSON = "submissions_json"
    SUBMISSIONS_PAGE_JSON = "submissions_page_json"
    COMPANYFACTS_JSON = "companyfacts_json"
    BULK_CANDIDATE_EXTRACT = "bulk_candidate_extract"
    NORMALIZED_DOCUMENT = "normalized_document"
    SECTION_MANIFEST = "section_manifest"
    CHUNK_SET = "chunk_set"
    XBRL_FACT_EXTRACT = "xbrl_fact_extract"
    CANDIDATE_MANIFEST = "candidate_manifest"
    CORPUS_MANIFEST = "corpus_manifest"
    EVIDENCE_PACK = "evidence_pack"
    EVAL_RESULTS = "eval_results"
    PREFLIGHT_REPORT = "preflight_report"


class ArtifactStatus(StrEnum):
    REGISTERED = "registered"
    STORED = "stored"
    VERIFIED = "verified"
    FAILED = "failed"
    QUARANTINED = "quarantined"
    SUPERSEDED = "superseded"
    DELETED = "deleted"


class ChunkContentType(StrEnum):
    NARRATIVE = "narrative"
    TABLE = "table"
    MIXED = "mixed"


class Confidence(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


# ---- §3.4 Financial data --------------------------------------------------------------------------
class PeriodType(StrEnum):
    INSTANT = "instant"
    DURATION = "duration"


class FactSourceKind(StrEnum):
    COMPANYFACTS = "companyfacts"
    FILING_XBRL = "filing_xbrl"


class FactStatus(StrEnum):
    ACTIVE = "active"
    CONFLICTED = "conflicted"
    WITHDRAWN = "withdrawn"


class PeriodBasis(StrEnum):
    FY = "FY"
    Q = "Q"
    YTD = "YTD"
    INSTANT = "INSTANT"


class PeriodSpecKind(StrEnum):
    LATEST_FY = "latest_fy"
    FISCAL_YEAR = "fiscal_year"
    LATEST_QUARTER = "latest_quarter"
    FISCAL_QUARTER = "fiscal_quarter"
    LATEST_INSTANT = "latest_instant"
    AS_OF = "as_of"


class FactSelectionPolicy(StrEnum):
    LATEST_ANNUAL_REPORT_BASIS = "latest_annual_report_basis"
    LATEST_QUARTERLY_REPORT_BASIS = "latest_quarterly_report_basis"
    LATEST_FILED = "latest_filed"
    AS_ORIGINALLY_REPORTED = "as_originally_reported"


class CalcStatus(StrEnum):
    OK = "ok"
    OK_WITH_WARNINGS = "ok_with_warnings"
    NOT_COMPUTABLE = "not_computable"
    NOT_MEANINGFUL = "not_meaningful"
    CONFLICT = "conflict"


# ---- §3.5 Jobs ------------------------------------------------------------------------------------
class JobType(StrEnum):
    DISCOVERY_RUN = "discovery_run"
    AVAILABILITY_REFRESH = "availability_refresh"
    SUBMISSIONS_REFRESH = "submissions_refresh"
    COMPANYFACTS_REFRESH = "companyfacts_refresh"
    FILING_INGEST = "filing_ingest"
    FILING_REPARSE = "filing_reparse"
    INDEX_BUILD = "index_build"
    INDEX_ACTIVATE = "index_activate"
    INTEGRITY_CHECK = "integrity_check"
    RETENTION_GC = "retention_gc"
    EVAL_RUN = "eval_run"
    PREFLIGHT = "preflight"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    DEAD_LETTER = "dead_letter"
    CANCELLED = "cancelled"


# ---- §3.6 Agent and answers -----------------------------------------------------------------------
class Intent(StrEnum):
    COMPANY_FACT = "company_fact"
    FINANCIAL_METRIC = "financial_metric"
    COMPARISON = "comparison"
    RISK_REGULATORY = "risk_regulatory"
    INDUSTRY_RESEARCH = "industry_research"
    CATALOGUE_QUESTION = "catalogue_question"
    HELP = "help"


class PolicyDecision(StrEnum):
    ALLOW = "allow"
    REFUSE_OUT_OF_DOMAIN = "refuse_out_of_domain"
    REFUSE_INVESTMENT_ADVICE = "refuse_investment_advice"
    REFUSE_PROMPT_INJECTION = "refuse_prompt_injection"
    REFUSE_SECRETS_REQUEST = "refuse_secrets_request"
    CLARIFY = "clarify"


class RunStatus(StrEnum):
    COMPLETED = "completed"
    ABSTAINED = "abstained"
    REFUSED = "refused"
    NEEDS_CLARIFICATION = "needs_clarification"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    BUDGET_EXHAUSTED = "budget_exhausted"


class EvidenceKind(StrEnum):
    CHUNK = "chunk"
    FACT = "fact"
    CALCULATION = "calculation"
    CATALOGUE = "catalogue"


class CitationValidationStatus(StrEnum):
    VALID = "valid"
    INVALID = "invalid"
    WEAK_SUPPORT = "weak_support"


class GraphNode(StrEnum):
    INGRESS = "ingress"
    POLICY_GATE = "policy_gate"
    PLANNER = "planner"
    EXECUTOR = "executor"
    SYNTHESIZER = "synthesizer"
    CRITIC = "critic"
    FINALIZE = "finalize"


class ChatSessionStatus(StrEnum):
    ACTIVE = "active"
    CLOSED = "closed"
    EXPIRED = "expired"


# ---- §3.6a Data warnings --------------------------------------------------------------------------
class WarningCode(StrEnum):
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


# ---- §3.7 Error codes (subset used across the UI boundary) ---------------------------------------
class ErrorCode(StrEnum):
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
    INDEX_NOT_READY = "INDEX_NOT_READY"
    QDRANT_UNAVAILABLE = "QDRANT_UNAVAILABLE"
    RETRIEVAL_EMPTY = "RETRIEVAL_EMPTY"
    RETRIEVAL_INSUFFICIENT = "RETRIEVAL_INSUFFICIENT"
    # Model
    LLM_TIMEOUT = "LLM_TIMEOUT"
    LLM_HTTP_5XX = "LLM_HTTP_5XX"
    LLM_RATE_LIMITED = "LLM_RATE_LIMITED"
    LLM_QUOTA_EXCEEDED = "LLM_QUOTA_EXCEEDED"
    # Agent / tools
    TOOL_INPUT_INVALID = "TOOL_INPUT_INVALID"
    TOOL_TIMEOUT = "TOOL_TIMEOUT"
    TOOL_FAILED = "TOOL_FAILED"
    GRAPH_DEADLINE_EXCEEDED = "GRAPH_DEADLINE_EXCEEDED"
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
