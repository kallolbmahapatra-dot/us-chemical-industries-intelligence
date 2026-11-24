"""Canonical enumerations (conventions §3; F §4.1: ``StrEnum`` with exactly the normative values).

PR #5 implements only the enumerations used by the integration foundation. Each enumeration that
is present carries its complete value set from ``00_CONVENTIONS_AND_GLOSSARY.md``; no value is
added, renamed or omitted. Further enumerations are added with the modules that need them.
"""

from __future__ import annotations

from enum import StrEnum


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


class StorageCodec(StrEnum):
    """Conventions §3.3; ``storage_location.codec`` (E §3.4)."""

    identity = "identity"
    gzip = "gzip"


class LexicalMode(StrEnum):
    """Conventions §3.3; ADR-0004 selects ``qdrant_fulltext_bm25``."""

    qdrant_fulltext_bm25 = "qdrant_fulltext_bm25"
    qdrant_sparse_idf = "qdrant_sparse_idf"


class VectorDistance(StrEnum):
    """Conventions §3.6b; ``index_manifest.distance`` (CII uses ``cosine``)."""

    cosine = "cosine"
    dot = "dot"
    euclid = "euclid"


class Intent(StrEnum):
    """Conventions §3.6; ``query_run.intent`` (E, sql/0010); ``Plan.intent`` (I §3)."""

    company_fact = "company_fact"
    financial_metric = "financial_metric"
    comparison = "comparison"
    risk_regulatory = "risk_regulatory"
    industry_research = "industry_research"
    catalogue_question = "catalogue_question"
    help = "help"


class RunStatus(StrEnum):
    """Conventions §3.6 final outcomes; ``query_run.status`` also allows ``running`` (sql/0010)."""

    completed = "completed"
    abstained = "abstained"
    refused = "refused"
    needs_clarification = "needs_clarification"
    failed = "failed"
    timed_out = "timed_out"
    budget_exhausted = "budget_exhausted"


class ToolName(StrEnum):
    """Conventions §3.6; F §5 (the first six are planner-visible, ``validate_citations`` is critic-only)."""

    catalogue_lookup = "catalogue_lookup"
    filing_registry_lookup = "filing_registry_lookup"
    hybrid_retrieve = "hybrid_retrieve"
    financial_fact_lookup = "financial_fact_lookup"
    calculate_metric = "calculate_metric"
    compare_metrics = "compare_metrics"
    validate_citations = "validate_citations"


class GraphNode(StrEnum):
    """Conventions §3.6b; ``query_step.node`` (sql/0010); the nodes of I §2."""

    ingress = "ingress"
    policy_gate = "policy_gate"
    planner = "planner"
    executor = "executor"
    synthesizer = "synthesizer"
    critic = "critic"
    finalize = "finalize"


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
    "ErrorCode",
    "GraphNode",
    "Intent",
    "LexicalMode",
    "ModelCallPurpose",
    "RunStatus",
    "StorageCodec",
    "ToolName",
    "VectorDistance",
]
