"""Legacy validator regression tests against synthetic Qdrant 1.20.x payloads; not v2.0.0 acceptance tests."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from cii.platform.vectorstore.qdrant_schema import (
    QDRANT_DEV_COLLECTION_SPEC_V1_0_1,
    REQUIRED_DATETIME_INDEXES,
    REQUIRED_KEYWORD_INDEXES,
    ExpectedCollectionSchema,
    parse_server_version,
    server_version_supported,
    validate_collection_schema,
)
from tests.helpers import load_qdrant_fixture, valid_collection_result

Mutation = Callable[[dict[str, Any]], None]


def _lexical_params(result: dict[str, Any]) -> dict[str, Any]:
    return result["payload_schema"]["lexical_text"]["params"]


def test_spec_constants_match_the_approved_contract() -> None:
    spec = QDRANT_DEV_COLLECTION_SPEC_V1_0_1
    assert (spec.dense_vector_name, spec.dense_dimensions, spec.dense_distance.value) == (
        "dense", 384, "cosine",
    )
    assert spec.lexical_field == "lexical_text" and spec.lexical_tokenizer == "word"
    assert REQUIRED_KEYWORD_INDEXES == (
        "chunk_id", "cik", "accession_number", "form", "section", "document_status",
    )
    assert REQUIRED_DATETIME_INDEXES == ("filing_date",)


@pytest.mark.parametrize(
    "fixture",
    ["synthetic_collection_cii_dev_v1_rest.json",
     "synthetic_collection_cii_dev_v1_tagged_text_params.json"],
)
def test_synthetic_1_20_payloads_satisfy_the_contract(fixture: str) -> None:
    report = validate_collection_schema(load_qdrant_fixture(fixture)["result"])
    assert report.ok
    assert report.failures == ()
    assert report.warnings == ()


@pytest.mark.parametrize("scoring", [True, "bm25", {"type": "bm25"}, {"type": "BM25"}])
def test_bm25_scoring_serializations_are_accepted(scoring: Any) -> None:
    result = valid_collection_result()
    _lexical_params(result)["scoring"] = scoring
    assert validate_collection_schema(result).ok


def _set(path: tuple[str, ...], value: Any) -> Mutation:
    def mutate(result: dict[str, Any]) -> None:
        target = result
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value

    return mutate


def _drop(path: tuple[str, ...]) -> Mutation:
    def mutate(result: dict[str, Any]) -> None:
        target = result
        for key in path[:-1]:
            target = target[key]
        target.pop(path[-1])

    return mutate


VECTOR = ("config", "params", "vectors")
LEXICAL = ("payload_schema", "lexical_text")
LEXICAL_PARAMS = (*LEXICAL, "params")

FAILING = [
    ("dense vector missing", _drop((*VECTOR, "dense")), "named dense vector is missing"),
    ("unnamed single vector", _set(VECTOR, {"size": 384, "distance": "Cosine"}),
     "named dense vector is missing"),
    ("wrong dimension", _set((*VECTOR, "dense", "size"), 768), "dimension does not match"),
    ("boolean dimension", _set((*VECTOR, "dense", "size"), True), "dimension does not match"),
    ("dot distance", _set((*VECTOR, "dense", "distance"), "Dot"), "distance must be Cosine"),
    ("no payload schema", _set(("payload_schema",), None), "payload schema is missing"),
    ("lexical index missing", _drop(LEXICAL), "required lexical_text full-text index is missing"),
    ("lexical not text", _set((*LEXICAL, "data_type"), "keyword"),
     "lexical_text index must have data_type text"),
    ("whitespace tokenizer", _set((*LEXICAL_PARAMS, "tokenizer"), "whitespace"),
     "tokenizer must be word"),
    ("lowercase off", _set((*LEXICAL_PARAMS, "lowercase"), False), "lowercase normalization"),
    ("lowercase missing", _drop((*LEXICAL_PARAMS, "lowercase")), "lowercase normalization"),
    ("phrase matching off", _set((*LEXICAL_PARAMS, "phrase_matching"), False), "phrase matching"),
    ("scoring missing", _drop((*LEXICAL_PARAMS, "scoring")), "BM25 scoring is not enabled"),
    ("scoring not bm25", _set((*LEXICAL_PARAMS, "scoring"), {"type": "tf"}),
     "BM25 scoring is not enabled"),
    ("scoring false", _set((*LEXICAL_PARAMS, "scoring"), False), "BM25 scoring is not enabled"),
    ("filing_date keyword", _set(("payload_schema", "filing_date", "data_type"), "keyword"),
     "payload index filing_date must have data_type datetime"),
    ("filing_date missing", _drop(("payload_schema", "filing_date")),
     "required datetime index is missing: filing_date"),
    *[
        (f"{name} missing", _drop(("payload_schema", name)),
         f"required keyword index is missing: {name}")
        for name in REQUIRED_KEYWORD_INDEXES
    ],
    ("chunk_id wrong type", _set(("payload_schema", "chunk_id", "data_type"), "uuid"),
     "payload index chunk_id must have data_type keyword"),
]


@pytest.mark.parametrize(("case", "mutate", "message"), FAILING, ids=[c[0] for c in FAILING])
def test_contract_violations_are_failures(case: str, mutate: Mutation, message: str) -> None:
    result = valid_collection_result()
    mutate(result)
    report = validate_collection_schema(result)
    assert not report.ok
    assert any(message in failure for failure in report.failures), report.failures


def test_verbatim_text_index_does_not_satisfy_lexical_text() -> None:
    result = valid_collection_result()
    result["payload_schema"]["text"] = result["payload_schema"].pop("lexical_text")
    report = validate_collection_schema(result)
    assert "required lexical_text full-text index is missing" in report.failures


def test_optional_report_period_index_produces_warnings_only() -> None:
    result = valid_collection_result()
    result["payload_schema"].pop("report_period_end")
    report = validate_collection_schema(result)
    assert report.ok
    assert report.warnings == ("optional report_period_end datetime index is not present",)
    result["payload_schema"]["report_period_end"] = {"data_type": "keyword"}
    report = validate_collection_schema(result)
    assert report.ok
    assert report.warnings == ("optional report_period_end index exists with an unexpected type",)


def test_expected_schema_is_parameterizable_for_the_preflight() -> None:
    result = valid_collection_result()
    result["config"]["params"]["vectors"] = {"other": {"size": 8, "distance": "Cosine"}}
    expected = ExpectedCollectionSchema(dense_vector_name="other", dense_dimensions=8)
    assert validate_collection_schema(result, expected).ok


@pytest.mark.parametrize(
    ("raw", "parsed", "supported"),
    [
        ("1.20.2", (1, 20, 2), True),
        ("1.20.0", (1, 20, 0), True),
        ("v1.21.3", (1, 21, 3), True),
        ("2.0.0-rc1", (2, 0, 0), True),
        ("1.19.9", (1, 19, 9), False),
        ("1.20", None, False),
        ("latest", None, False),
        (None, None, False),
        (1.2, None, False),
    ],
)
def test_server_version_parsing(raw: Any, parsed: Any, supported: bool) -> None:
    assert parse_server_version(raw) == parsed
    assert server_version_supported(raw) is supported


def test_root_fixture_reports_a_supported_version() -> None:
    assert server_version_supported(load_qdrant_fixture("synthetic_root_v1_20_2.json")["version"])
