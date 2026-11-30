"""Legacy-only validation of a Qdrant collection read-back against superseded spec v1.0.1.

Historical source: the superseded ``docs/infrastructure/qdrant-dev-collection-spec.v1.0.1.md`` §2 and §5 and
ADR-0004. This is the single implementation of the schema rules; ``cii.preflight`` uses it too.

This is a legacy conformance check only, not an M6 readiness gate. The superseded spec conflicts with the
architecture's index and payload contracts (AMB-08, unresolved; see
``docs/implementation/qdrant-schema-reconciliation-proposal.md``), so passing it does not mean the
collection satisfies the M6 retrieval contract, and it must not be used as the M6 gate.

The functions accept the raw ``result`` object of ``GET /collections/{name}`` so that response
compatibility can be asserted against recorded or synthetic Qdrant 1.20.x payloads. Missing
required indexes or wrong required parameters are failures; missing optional indexes are
warnings (spec §5).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from cii.contracts.enums import VectorDistance

SPEC_VERSION = "1.0.1"
MINIMUM_SERVER_VERSION: tuple[int, int, int] = (1, 20, 0)  # spec §2: BM25 on full-text indexes

# Spec §5 minimum filter index set. Do not index fields that no query filter uses.
REQUIRED_KEYWORD_INDEXES: tuple[str, ...] = (
    "chunk_id",
    "cik",
    "accession_number",
    "form",
    "section",
    "document_status",
)
REQUIRED_DATETIME_INDEXES: tuple[str, ...] = ("filing_date",)
OPTIONAL_DATETIME_INDEXES: tuple[str, ...] = ("report_period_end",)

_VERSION = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)")


@dataclass(frozen=True, slots=True)
class ExpectedCollectionSchema:
    """Legacy expected read-back schema; not the approved v2.0.0 collection acceptance contract."""

    dense_vector_name: str = "dense"
    dense_dimensions: int = 384
    dense_distance: VectorDistance = VectorDistance.cosine
    lexical_field: str = "lexical_text"
    lexical_tokenizer: str = "word"
    keyword_indexes: tuple[str, ...] = REQUIRED_KEYWORD_INDEXES
    datetime_indexes: tuple[str, ...] = REQUIRED_DATETIME_INDEXES
    optional_datetime_indexes: tuple[str, ...] = OPTIONAL_DATETIME_INDEXES


QDRANT_DEV_COLLECTION_SPEC_V1_0_1 = ExpectedCollectionSchema()


@dataclass(frozen=True, slots=True)
class SchemaReport:
    failures: tuple[str, ...]
    warnings: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.failures


def parse_server_version(raw: Any) -> tuple[int, int, int] | None:
    if not isinstance(raw, str):
        return None
    match = _VERSION.match(raw.strip())
    if match is None:
        return None
    major, minor, patch = (int(group) for group in match.groups())
    return major, minor, patch


def server_version_supported(raw: Any) -> bool:
    parsed = parse_server_version(raw)
    return parsed is not None and parsed >= MINIMUM_SERVER_VERSION


def _index_params(index: Any) -> dict[str, Any]:
    """Normalize payload-index params across Qdrant REST serialization forms.

    Qdrant REST returns ``params`` as a typed object with a ``type`` discriminator
    (``{"type": "text", "tokenizer": ...}``); some client versions emit a tagged form
    (``{"text": {...}}``). Both are accepted.
    """
    if not isinstance(index, dict):
        return {}
    params = index.get("params", {})
    if not isinstance(params, dict):
        return {}
    text_params = params.get("text")
    if isinstance(text_params, dict):
        return text_params
    return params


def _bm25_enabled(value: Any) -> bool:
    if value is True or value == "bm25":
        return True
    if isinstance(value, dict):
        kind = value.get("type")
        return isinstance(kind, str) and kind.lower() == "bm25"
    return False


def validate_collection_schema(
    result: Mapping[str, Any],
    expected: ExpectedCollectionSchema = QDRANT_DEV_COLLECTION_SPEC_V1_0_1,
) -> SchemaReport:
    """Validate the ``result`` object of ``GET /collections/{name}``."""
    failures: list[str] = []
    warnings: list[str] = []
    config = result.get("config", {}) if isinstance(result, Mapping) else {}
    params = config.get("params", {}) if isinstance(config, dict) else {}
    vectors = params.get("vectors", {}) if isinstance(params, dict) else {}
    vector = vectors.get(expected.dense_vector_name) if isinstance(vectors, dict) else None

    if not isinstance(vector, dict):
        failures.append("configured named dense vector is missing or has an unexpected schema")
    else:
        size = vector.get("size")
        if isinstance(size, bool) or size != expected.dense_dimensions:
            failures.append("dense-vector dimension does not match configured model dimension")
        if str(vector.get("distance", "")).lower() != expected.dense_distance.value:
            failures.append(
                f"dense-vector distance must be {expected.dense_distance.value.capitalize()}"
            )

    payload_schema = result.get("payload_schema", {}) if isinstance(result, Mapping) else None
    if not isinstance(payload_schema, dict):
        failures.append("collection payload schema is missing or invalid")
        return SchemaReport(tuple(failures), tuple(warnings))

    field = expected.lexical_field
    lexical_index = payload_schema.get(field)
    if not isinstance(lexical_index, dict):
        failures.append(f"required {field} full-text index is missing")
    elif lexical_index.get("data_type") != "text":
        failures.append(f"{field} index must have data_type text")
    else:
        text_params = _index_params(lexical_index)
        if text_params.get("tokenizer") != expected.lexical_tokenizer:
            failures.append(f"{field} tokenizer must be {expected.lexical_tokenizer}")
        if text_params.get("lowercase") is not True:
            failures.append(f"{field} lowercase normalization must be enabled")
        if text_params.get("phrase_matching") is not True:
            failures.append(f"{field} phrase matching must be enabled")
        if not _bm25_enabled(text_params.get("scoring")):
            failures.append(f"{field} BM25 scoring is not enabled")

    for name in expected.keyword_indexes:
        entry = payload_schema.get(name)
        if not isinstance(entry, dict):
            failures.append(f"required keyword index is missing: {name}")
        elif entry.get("data_type") != "keyword":
            failures.append(f"payload index {name} must have data_type keyword")

    for name in expected.datetime_indexes:
        entry = payload_schema.get(name)
        if not isinstance(entry, dict):
            failures.append(f"required datetime index is missing: {name}")
        elif entry.get("data_type") != "datetime":
            failures.append(f"payload index {name} must have data_type datetime")

    for name in expected.optional_datetime_indexes:
        entry = payload_schema.get(name)
        if entry is None:
            warnings.append(f"optional {name} datetime index is not present")
        elif not isinstance(entry, dict) or entry.get("data_type") != "datetime":
            warnings.append(f"optional {name} index exists with an unexpected type")

    return SchemaReport(tuple(failures), tuple(warnings))


__all__ = [
    "MINIMUM_SERVER_VERSION",
    "OPTIONAL_DATETIME_INDEXES",
    "QDRANT_DEV_COLLECTION_SPEC_V1_0_1",
    "REQUIRED_DATETIME_INDEXES",
    "REQUIRED_KEYWORD_INDEXES",
    "SPEC_VERSION",
    "ExpectedCollectionSchema",
    "SchemaReport",
    "parse_server_version",
    "server_version_supported",
    "validate_collection_schema",
]
