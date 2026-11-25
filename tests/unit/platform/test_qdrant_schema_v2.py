"""Validator of a collection read-back against the PROPOSED v2.0.0 contract (not normative).

The fixtures ``tests/fixtures/qdrant/synthetic_v2_*.json`` are SYNTHETIC: written by hand in the
Qdrant 1.20.x REST read-back shape, never captured from a server (each file says so in its
``_synthetic`` key). Negative cases copy a valid fixture and change one field.
"""

from __future__ import annotations

from typing import Any

import pytest

from cii.platform.vectorstore.qdrant_schema import validate_collection_schema
from cii.platform.vectorstore.qdrant_schema_v2 import (
    CONTRACT_LABEL,
    REQUIRED_INDEXES,
    validate_collection_schema_v2,
)
from cii.platform.vectorstore.search_port import DenseLayout
from tests.helpers import load_qdrant_fixture

MULTI = "synthetic_v2_collection_multivector_rest.json"
PLAIN = "synthetic_v2_collection_plain_tagged_text_params.json"


def result(name: str = MULTI) -> dict[str, Any]:
    fixture = load_qdrant_fixture(name)
    assert "SYNTHETIC" in fixture["_synthetic"]
    return fixture["result"]


def lexical_params(data: dict[str, Any]) -> dict[str, Any]:
    params = data["payload_schema"]["lexical_text"]["params"]
    return params.get("text", params)


def test_the_report_is_labelled_proposed_and_not_normative() -> None:
    report = validate_collection_schema_v2(result())
    assert report.contract == CONTRACT_LABEL
    assert "not normative" in CONTRACT_LABEL


def test_the_multivector_fixture_conforms_and_reports_its_layout() -> None:
    report = validate_collection_schema_v2(result(MULTI))
    assert report.ok, report.failures
    assert report.warnings == ()
    assert report.layout == DenseLayout.multivector_maxsim.value


def test_the_plain_tagged_fixture_conforms_with_a_warning_for_the_chunk_id_index() -> None:
    report = validate_collection_schema_v2(result(PLAIN))
    assert report.ok, report.failures
    assert report.layout == DenseLayout.single_vector.value
    assert report.warnings == ("index on chunk_id has no documented filter consumer (register §3)",)


def test_exactly_eleven_indexes_are_required() -> None:
    assert len(REQUIRED_INDEXES) == 11


def test_an_expected_layout_mismatch_fails() -> None:
    report = validate_collection_schema_v2(
        result(MULTI), expected_layout=DenseLayout.single_vector.value
    )
    assert "dense layout is multivector_maxsim, expected single_vector" in report.failures


@pytest.mark.parametrize(
    ("change", "failure"),
    [
        (lambda d: lexical_params(d).__setitem__("phrase_matching", True),
         "lexical_text phrase matching must be disabled (AMB-08 D07)"),
        (lambda d: lexical_params(d).__setitem__("scoring", False),
         "lexical_text BM25 scoring is not enabled"),
        (lambda d: lexical_params(d).pop("stemmer"),
         "lexical_text stemmer must be Snowball English"),
        (lambda d: lexical_params(d).__setitem__("stemmer", {"type": "snowball", "language": "german"}),
         "lexical_text stemmer must be Snowball English"),
        (lambda d: lexical_params(d).__setitem__("stopwords", {"languages": ["english"], "custom": ["x"]}),
         "lexical_text stopwords must be English"),
        (lambda d: lexical_params(d).__setitem__("tokenizer", "whitespace"),
         "lexical_text tokenizer must be word"),
        (lambda d: lexical_params(d).__setitem__("lowercase", False),
         "lexical_text lowercase normalization must be enabled"),
        (lambda d: d["payload_schema"].pop("issuer_ids"),
         "required keyword index is missing: issuer_ids"),
        (lambda d: d["payload_schema"]["is_amendment"].__setitem__("data_type", "keyword"),
         "payload index is_amendment must have data_type bool"),
        (lambda d: d["payload_schema"]["filing_date_int"]["params"].__setitem__("range", False),
         "integer index filing_date_int must not disable range"),
        (lambda d: d["payload_schema"]["fiscal_year"]["params"].__setitem__("lookup", False),
         "integer index fiscal_year must not disable lookup"),
        (lambda d: d["config"]["params"]["vectors"]["dense"].__setitem__("size", 768),
         "dense vector size must be 384"),
        (lambda d: d["config"]["params"]["vectors"]["dense"].__setitem__("distance", "Dot"),
         "dense vector distance must be Cosine"),
        (lambda d: d["config"]["params"]["vectors"]["dense"].__setitem__(
            "multivector_config", {"comparator": "sum"}),
         "dense multivector comparator must be max_sim"),
        (lambda d: d["config"]["params"]["vectors"].pop("dense"),
         "named dense vector 'dense' is missing or has an unexpected schema"),
    ],
)
def test_negative_cases_fail(change: Any, failure: str) -> None:
    data = result(MULTI)
    change(data)
    report = validate_collection_schema_v2(data)
    assert not report.ok
    assert failure in report.failures


@pytest.mark.parametrize("scoring", [True, "bm25", {"type": "bm25"}, {"type": "BM25"}])
def test_every_bm25_serialization_is_accepted(scoring: Any) -> None:
    data = result(MULTI)
    lexical_params(data)["scoring"] = scoring
    assert validate_collection_schema_v2(data).ok


def test_absent_phrase_matching_is_accepted_as_disabled() -> None:
    data = result(MULTI)
    lexical_params(data).pop("phrase_matching")
    assert validate_collection_schema_v2(data).ok


@pytest.mark.parametrize("name", ["filing_id", "ciks", "form", "chunker_id"])
def test_discouraged_indexes_are_warnings(name: str) -> None:
    data = result(MULTI)
    data["payload_schema"][name] = {"data_type": "keyword", "points": 0}
    report = validate_collection_schema_v2(data)
    assert report.ok
    assert any(name in warning for warning in report.warnings)


def test_undocumented_indexes_are_warnings() -> None:
    data = result(MULTI)
    data["payload_schema"]["custom_field"] = {"data_type": "keyword"}
    assert validate_collection_schema_v2(data).warnings == ("undocumented payload index: custom_field",)


def test_missing_payload_schema_fails() -> None:
    data = result(MULTI)
    del data["payload_schema"]
    assert "collection payload schema is missing or invalid" in (
        validate_collection_schema_v2(data).failures
    )


def test_the_legacy_v1_check_stays_separate_and_rejects_a_v2_collection() -> None:
    # The legacy v1.0.1 interim check requires phrase matching and v1 field names; a v2 collection
    # fails it. Both validators exist side by side; neither changes the other.
    assert not validate_collection_schema(result(MULTI)).ok
