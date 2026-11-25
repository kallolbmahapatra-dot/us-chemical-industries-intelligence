"""Validation of a Qdrant collection read-back against the PROPOSED collection contract v2.0.0.

**Proposed v2.0.0 — not normative until approved.** ``docs/infrastructure/qdrant-collection-spec.
v2.0.0.md`` is a proposal (ADR-0017 D-03; AMB-08 register §8). This validator encodes the
owner-selected inputs to it (AMB-08 D07, D10; register §3) so that a collection can be checked
offline; passing it is not an approval of the collection, and nothing here assumes the proposal
is live. The legacy v1.0.1 check (``qdrant_schema.py``) is unchanged and separate.

What it checks (``GET /collections/{name}`` ``result`` object):

* the named dense vector ``dense``: size 384, distance Cosine, either a plain vector or a
  multivector with comparator ``max_sim`` (reported as the layout; the layout itself is an open
  owner gate, ADR-0017 D-02 item 8);
* the exact eleven indexes of register §3 with their types (missing or wrongly typed ones are
  failures; an integer index whose ``range``/``lookup`` capability the filter needs is disabled is
  a failure);
* the lexical index on ``lexical_text``: word tokenizer, lowercase, Snowball English stemmer,
  English stopwords, BM25 scoring enabled (``true``, ``"bm25"`` or ``{"type": "bm25"}``) and
  phrase matching NOT enabled;
* indexes on ``chunk_id``, ``filing_id``, ``ciks``, ``form`` or ``chunker_id`` (register §3:
  "do not index ... without a new documented consumer") and any other undocumented index are
  warnings.

Both serializations of text-index parameters are accepted (typed ``{"type": "text", ...}`` and
tagged ``{"text": {...}}``), as in the legacy check.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from cii.platform.vectorstore.search_port import DenseLayout

CONTRACT_LABEL: Final = "proposed v2.0.0 — not normative until approved"
SPEC_VERSION: Final = "2.0.0"
DENSE_VECTOR_NAME: Final = "dense"
DENSE_DIMENSIONS: Final = 384
LEXICAL_FIELD: Final = "lexical_text"

# Register §3 (AMB-08 D10): the exact required index set and the Qdrant data type of each.
REQUIRED_INDEXES: Final[dict[str, str]] = {
    "issuer_ids": "keyword",
    "form_family": "keyword",
    "is_amendment": "bool",
    "filing_date_int": "integer",
    "report_period_end_int": "integer",
    "fiscal_year": "integer",
    "section_code": "keyword",
    "content_type": "keyword",
    "accession_number": "keyword",
    "doc_status": "keyword",
    LEXICAL_FIELD: "text",
}
# Integer capabilities each filter needs: ranges for dates, lookup (MatchAny) for fiscal_year.
_INTEGER_CAPABILITY: Final[dict[str, str]] = {
    "filing_date_int": "range",
    "report_period_end_int": "range",
    "fiscal_year": "lookup",
}
DISCOURAGED_INDEXES: Final = ("chunk_id", "filing_id", "ciks", "form", "chunker_id")

LAYOUT_PLAIN: Final = DenseLayout.single_vector.value
LAYOUT_MULTIVECTOR: Final = DenseLayout.multivector_maxsim.value


@dataclass(frozen=True, slots=True)
class SchemaV2Report:
    """Result of the proposed-v2.0.0 check. ``layout`` is None when the dense vector is invalid."""

    failures: tuple[str, ...]
    warnings: tuple[str, ...]
    layout: str | None
    contract: str = CONTRACT_LABEL

    @property
    def ok(self) -> bool:
        return not self.failures


def _text_params(index: Mapping[str, Any]) -> dict[str, Any]:
    params = index.get("params", {})
    if not isinstance(params, dict):
        return {}
    tagged = params.get("text")
    return tagged if isinstance(tagged, dict) else params


def _bm25_enabled(value: Any) -> bool:
    if value is True:
        return True
    if isinstance(value, str):
        return value.lower() == "bm25"
    if isinstance(value, dict):
        kind = value.get("type")
        return isinstance(kind, str) and kind.lower() == "bm25"
    return False


def _is_english(value: Any) -> bool:
    return isinstance(value, str) and value.strip().lower() == "english"


def _stemmer_ok(value: Any) -> bool:
    if not isinstance(value, dict):
        return False
    kind = value.get("type")
    return (
        isinstance(kind, str) and kind.lower() == "snowball" and _is_english(value.get("language"))
    )


def _stopwords_ok(value: Any) -> bool:
    if _is_english(value):
        return True
    if isinstance(value, dict):
        languages = value.get("languages")
        custom = value.get("custom")
        return (
            isinstance(languages, list)
            and len(languages) == 1
            and _is_english(languages[0])
            and not custom
        )
    return False


def _dense_layout(vectors: Any, failures: list[str]) -> str | None:
    vector = vectors.get(DENSE_VECTOR_NAME) if isinstance(vectors, dict) else None
    if not isinstance(vector, dict):
        failures.append("named dense vector 'dense' is missing or has an unexpected schema")
        return None
    size = vector.get("size")
    valid = True
    if isinstance(size, bool) or size != DENSE_DIMENSIONS:
        failures.append(f"dense vector size must be {DENSE_DIMENSIONS}")
        valid = False
    if str(vector.get("distance", "")).lower() != "cosine":
        failures.append("dense vector distance must be Cosine")
        valid = False
    multivector = vector.get("multivector_config")
    layout = LAYOUT_PLAIN
    if multivector is not None:
        comparator = multivector.get("comparator") if isinstance(multivector, dict) else None
        if not isinstance(comparator, str) or comparator.lower() != "max_sim":
            failures.append("dense multivector comparator must be max_sim")
            valid = False
        layout = LAYOUT_MULTIVECTOR
    return layout if valid else None


def _check_lexical(index: Mapping[str, Any], failures: list[str]) -> None:
    params = _text_params(index)
    if params.get("tokenizer") != "word":
        failures.append(f"{LEXICAL_FIELD} tokenizer must be word")
    if params.get("lowercase") is not True:
        failures.append(f"{LEXICAL_FIELD} lowercase normalization must be enabled")
    if not _stemmer_ok(params.get("stemmer")):
        failures.append(f"{LEXICAL_FIELD} stemmer must be Snowball English")
    if not _stopwords_ok(params.get("stopwords")):
        failures.append(f"{LEXICAL_FIELD} stopwords must be English")
    if not _bm25_enabled(params.get("scoring")):
        failures.append(f"{LEXICAL_FIELD} BM25 scoring is not enabled")
    if params.get("phrase_matching") is True:
        failures.append(f"{LEXICAL_FIELD} phrase matching must be disabled (AMB-08 D07)")


def validate_collection_schema_v2(
    result: Mapping[str, Any], *, expected_layout: str | None = None
) -> SchemaV2Report:
    """Validate the ``result`` object of ``GET /collections/{name}`` against proposed v2.0.0."""
    failures: list[str] = []
    warnings: list[str] = []
    config = result.get("config", {}) if isinstance(result, Mapping) else {}
    params = config.get("params", {}) if isinstance(config, dict) else {}
    vectors = params.get("vectors", {}) if isinstance(params, dict) else {}
    layout = _dense_layout(vectors, failures)
    if expected_layout is not None and layout is not None and layout != expected_layout:
        failures.append(f"dense layout is {layout}, expected {expected_layout}")

    payload_schema = result.get("payload_schema") if isinstance(result, Mapping) else None
    if not isinstance(payload_schema, dict):
        failures.append("collection payload schema is missing or invalid")
        return SchemaV2Report(tuple(failures), tuple(warnings), layout)

    for name, data_type in REQUIRED_INDEXES.items():
        entry = payload_schema.get(name)
        if not isinstance(entry, dict):
            failures.append(f"required {data_type} index is missing: {name}")
            continue
        if entry.get("data_type") != data_type:
            failures.append(f"payload index {name} must have data_type {data_type}")
            continue
        if name == LEXICAL_FIELD:
            _check_lexical(entry, failures)
        capability = _INTEGER_CAPABILITY.get(name)
        index_params = entry.get("params")
        if capability and isinstance(index_params, dict) and index_params.get(capability) is False:
            failures.append(f"integer index {name} must not disable {capability}")

    for name in sorted(set(payload_schema) - set(REQUIRED_INDEXES)):
        if name in DISCOURAGED_INDEXES:
            warnings.append(f"index on {name} has no documented filter consumer (register §3)")
        else:
            warnings.append(f"undocumented payload index: {name}")
    return SchemaV2Report(tuple(failures), tuple(warnings), layout)


__all__ = [
    "CONTRACT_LABEL",
    "DISCOURAGED_INDEXES",
    "LAYOUT_MULTIVECTOR",
    "LAYOUT_PLAIN",
    "REQUIRED_INDEXES",
    "SPEC_VERSION",
    "SchemaV2Report",
    "validate_collection_schema_v2",
]
