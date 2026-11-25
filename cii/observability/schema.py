"""The CII trace schema (L §7.1; ``specs/trace_schema.v1.0.yaml``, runtime copy in ``config/``).

``DEFAULT_TRACE_SCHEMA`` is the schema of package 0.9.3, written out here so that the tracer needs
no file access and no ``cii.config``. ``tests/unit/observability/test_trace_schema.py`` fails when
it differs from the YAML file, so the two cannot drift apart silently. ``load_trace_schema`` reads
a schema file for a caller that wants the file to be the source at run time.

The schema is an allowlist: a trace, span or generation attribute that is not named here is not
recorded. Span and generation names may end in ``.*`` (``tool.*``, ``calc.*``, ``llm.*``); an
exact name wins over a wildcard.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final

from pydantic import Field, model_validator

from cii.contracts.base import ContractModel
from cii.observability.redaction import REDACTION_TEMPLATE

CONTENT_POLICY_LEVELS: Final = ("ids_only", "redacted_truncated", "full_local")
LIMIT_KEYS: Final = (
    "query", "answer_excerpt", "tool_free_text_arg", "evidence_text_per_item", "generation_output",
)
_MAX_SCHEMA_BYTES = 256 * 1024


class TraceSchemaError(ValueError):
    """A trace name, attribute or score that the trace schema does not allow."""


class TraceDefinition(ContractModel):
    id: str  # the correlation id the trace is keyed by: ``query_run_id`` or ``job_id``
    attributes: tuple[str, ...]
    input: dict[str, str] = Field(default_factory=dict)
    output: dict[str, str] = Field(default_factory=dict)


class GenerationDefinition(ContractModel):
    attributes: tuple[str, ...]
    prompt_ref_format: str
    messages: str
    output: str


class ScoreDefinition(ContractModel):
    names: tuple[str, ...]
    attach_to: str
    require: str


class RedactionDefinition(ContractModel):
    stages: tuple[str, ...]
    patterns: tuple[str, ...]
    replacement: str


class TraceSchema(ContractModel):
    """``trace_schema.v1.0.yaml`` as a validated, immutable model."""

    version: str
    status: str
    content_policy_levels: dict[str, str]
    never_traced: tuple[str, ...]
    limits_chars: dict[str, int]
    traces: dict[str, TraceDefinition]
    spans: dict[str, tuple[str, ...]]
    generations: dict[str, GenerationDefinition]
    scores: ScoreDefinition
    redaction: RedactionDefinition

    @model_validator(mode="after")
    def _supported(self) -> TraceSchema:
        if set(self.content_policy_levels) != set(CONTENT_POLICY_LEVELS):
            raise ValueError(f"content_policy_levels must be exactly {CONTENT_POLICY_LEVELS}")
        missing = [key for key in LIMIT_KEYS if key not in self.limits_chars]
        if missing:
            raise ValueError(f"limits_chars lacks {missing}")
        if any(limit < 1 for limit in self.limits_chars.values()):
            raise ValueError("limits_chars values must be positive")
        if self.redaction.replacement != REDACTION_TEMPLATE:
            # The redactor's tokens are fixed; a schema that asks for others cannot be honoured.
            raise ValueError(f"redaction.replacement must be {REDACTION_TEMPLATE!r}")
        if self.scores.attach_to not in self.traces:
            raise ValueError("scores.attach_to must name a trace")
        return self

    def trace_attributes(self, name: str) -> frozenset[str] | None:
        """Allowed attributes of trace ``name``; ``None`` when the schema has no such trace."""
        definition = self.traces.get(name)
        return None if definition is None else frozenset(definition.attributes)

    def span_attributes(self, name: str) -> frozenset[str] | None:
        """Allowed attributes of span ``name``; ``None`` when the schema has no such span."""
        allowed = _lookup(self.spans, name)
        return None if allowed is None else frozenset(allowed)

    def generation_attributes(self, name: str) -> frozenset[str] | None:
        """Allowed attributes of generation ``name``; ``None`` when the schema has none."""
        definition = _lookup(self.generations, name)
        return None if definition is None else frozenset(definition.attributes)

    def limit(self, key: str) -> int:
        return self.limits_chars[key]


def _lookup[T](table: Mapping[str, T], name: str) -> T | None:
    if name in table:
        return table[name]
    for pattern, value in table.items():
        if not pattern.endswith(".*"):
            continue
        prefix = pattern[:-1]  # ``tool.*`` matches ``tool.<something>``, not ``tool.`` itself
        if name.startswith(prefix) and len(name) > len(prefix):
            return value
    return None


_NODE_COMMON = ("step_no", "status", "duration_ms")
_DEFAULT: dict[str, Any] = {
    "version": "1.0.0",
    "status": "proposed",
    "content_policy_levels": {
        "ids_only": "identifiers, codes, counts, timings only",
        "redacted_truncated": "plus redacted texts truncated to the limits below (default)",
        "full_local": "full redacted texts; allowed only for the local sink in dev",
    },
    "never_traced": [
        "secrets", "ca_material", "raw_user_text_before_redaction", "reasoning_blocks",
        "http_auth_headers", "connection_strings",
    ],
    "limits_chars": {
        "query": 500,
        "answer_excerpt": 1000,
        "tool_free_text_arg": 300,
        "evidence_text_per_item": 600,
        "generation_output": 2000,
    },
    "traces": {
        "cii.query": {
            "id": "query_run_id",
            "attributes": [
                "env", "origin", "graph_version", "prompt_strategy", "model_id", "index_id",
                "chunker_id", "corpus_manifest_id", "eval_run_id", "case_id", "policy_decision",
                "intent", "plan_source", "status", "step_count", "repairs", "tool_call_count",
                "warning_codes", "latency_ms", "session_ref_hmac",
            ],
            "input": {"query_text_redacted": "str"},
            "output": {"status": "str", "answer_excerpt": "str", "citation_count": "int"},
        },
        "cii.job": {
            "id": "job_id",
            "attributes": [
                "job_type", "subject_type", "subject_key", "status", "attempts", "duration_ms",
                "sec_requests", "error_code",
            ],
        },
    },
    "spans": {
        "node.ingress": [
            *_NODE_COMMON, "input_digest", "output_digest", "error_code", "pii_found",
            "injection_signals",
        ],
        "node.policy_gate": [*_NODE_COMMON, "decision", "source", "rule_ids"],
        "node.planner": [*_NODE_COMMON, "plan_source", "intent", "steps", "validation_errors"],
        "node.executor": [
            *_NODE_COMMON, "tool_calls", "evidence_items", "calculations", "broadened",
        ],
        "node.synthesizer": [*_NODE_COMMON, "strategy", "repair"],
        "node.critic": [*_NODE_COMMON, "verdict", "violation_codes", "violation_digest"],
        "node.finalize": [*_NODE_COMMON, "final_status", "citations"],
        "tool.*": [
            "call_id", "args_summary", "status", "error_code", "duration_ms", "result_summary",
        ],
        "retrieval.dense": ["k", "candidates", "top_ids_ranks_scores", "latency_ms"],
        "retrieval.lexical": ["k", "mode", "candidates", "top_ids_ranks_scores", "latency_ms"],
        "retrieval.fusion": ["rrf_k", "fused", "collapsed_duplicates", "final_ids"],
        "calc.*": ["calc_key", "metric_id", "status", "value", "unit", "warnings"],
        "critic.checks": ["rule_results", "verdict"],
    },
    "generations": {
        "llm.*": {
            "attributes": [
                "model_id", "purpose", "prompt_ref", "max_tokens", "temperature_sent",
                "json_mode_sent", "finish_reason", "prompt_tokens", "completion_tokens",
                "tokens_estimated", "latency_ms", "raw_reasoning_present",
            ],
            "prompt_ref_format": "{prompt_id}@{version}#{sha256}",
            "messages": "per_content_policy",
            "output": "sanitized_truncated",
        },
    },
    "scores": {
        "names": [
            "recall_at_5", "recall_at_10", "mrr_at_10", "citation_validity",
            "citation_precision_auto", "citation_coverage", "calc_correct", "policy_correct",
            "abstention_correct", "latency_ms",
        ],
        "attach_to": "cii.query",
        "require": "eval_run_id",
    },
    "redaction": {
        "stages": ["cii_redactor_before_adapter", "sdk_mask_hook_at_export"],
        "patterns": [
            "configured_secret_values", "bearer_tokens", "api_key_like", "aws_style_keys",
            "connection_strings", "pem_blocks", "email", "phone", "card_like_numbers",
        ],
        "replacement": "[REDACTED:{kind}]",
    },
}
DEFAULT_TRACE_SCHEMA: Final = TraceSchema.model_validate(_DEFAULT)


def load_trace_schema(path: str | Path) -> TraceSchema:
    """Read and validate a trace schema YAML file (``config/trace_schema.v1.0.yaml``).

    The file is parsed with ``yaml.safe_load`` (no object construction) and refused when it is
    larger than 256 KiB. Raises ``TraceSchemaError`` when it is not a valid trace schema.
    """
    import yaml  # imported here so that importing the package does not load the YAML parser

    source = Path(path)
    if source.stat().st_size > _MAX_SCHEMA_BYTES:
        raise TraceSchemaError(f"trace schema file is larger than {_MAX_SCHEMA_BYTES} bytes")
    try:
        document = yaml.safe_load(source.read_text(encoding="utf-8"))
        return TraceSchema.model_validate(document)
    except (yaml.YAMLError, ValueError) as exc:
        raise TraceSchemaError(f"invalid trace schema file {source.name}: {exc}") from exc


__all__ = [
    "CONTENT_POLICY_LEVELS",
    "DEFAULT_TRACE_SCHEMA",
    "LIMIT_KEYS",
    "GenerationDefinition",
    "RedactionDefinition",
    "ScoreDefinition",
    "TraceDefinition",
    "TraceSchema",
    "TraceSchemaError",
    "load_trace_schema",
]
