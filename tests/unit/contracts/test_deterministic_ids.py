"""Deterministic identifiers, canonical JSON and hashes (conventions §2.2).

Every expectation is computed independently of ``cii.contracts.ids``: either with ``uuid.uuid5``
and ``hashlib`` on a name string spelled out here from the conventions §2.2 formula, or as a
literal that was computed once outside this repository's code. A change of the namespace, of a
formula or of the canonical JSON rules therefore fails here, because it would change every
identifier already stored.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum

import pytest

from cii.contracts import ids
from cii.contracts.base import ContractModel
from cii.contracts.enums import ArtifactType, FactSelectionPolicy

NS = uuid.UUID("6f1c1a52-3c0e-5b7e-9a51-0c11c2e0a000")
SHA = "ab" + "0" * 62
CONFIG_HASH = "cd" + "1" * 62
EMPTY_DIMS = "44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a"  # sha256("{}")
URL = "https://www.sec.gov/Archives/edgar/data/29915/000119312526352325/dow-20251231.htm"
ACCESSION = "0001193125-26-352325"


def _u(name: str) -> uuid.UUID:
    return uuid.uuid5(NS, name)


def test_namespace_is_the_fixed_constant() -> None:
    assert ids.NS_CII == NS
    assert str(ids.NS_CII) == "6f1c1a52-3c0e-5b7e-9a51-0c11c2e0a000"


def test_issuer_and_filing_ids() -> None:
    assert ids.issuer_id_for("0000029915") == _u("issuer:0000029915")
    assert str(ids.issuer_id_for("0000029915")) == "59afc067-11f0-5bc9-9c00-3c2956c993e2"
    assert ids.filing_id_for("0001193125-15-118890") == _u("filing:0001193125-15-118890")
    assert str(ids.filing_id_for("0001193125-15-118890")) == "cb6cf45d-c040-5221-8cbb-2f6794f46ae0"
    assert ids.issuer_id_for("0000029915").version == 5


def test_artifact_ids() -> None:
    original = ids.original_artifact_id(URL, SHA)
    assert original == _u(f"artifact:orig:{URL}:{SHA}")
    assert str(original) == "33e81261-90e7-5cc5-b5ff-99a650c0ad5d"

    derived = ids.derived_artifact_id(
        original, "normalized_document", "cii.ingestion.html_normalizer", "1.0.0", CONFIG_HASH
    )
    assert derived == _u(
        f"artifact:derived:{original}:normalized_document:"
        f"cii.ingestion.html_normalizer@1.0.0:{CONFIG_HASH}"
    )
    assert str(derived) == "f71e2d7d-99e5-5b81-a17b-ab8d3ff24a96"

    parentless = ids.parentless_derived_artifact_id("corpus_manifest", SHA)
    assert parentless == _u(f"artifact:derived:none:corpus_manifest:{SHA}")
    assert str(parentless) == "56b90f49-471e-5c94-8f89-46d26790327a"


def test_an_enum_member_and_its_value_give_the_same_artifact_id() -> None:
    original = ids.original_artifact_id(URL, SHA)
    by_value = ids.derived_artifact_id(original, "normalized_document", "p", "1", CONFIG_HASH)
    by_member = ids.derived_artifact_id(
        original, ArtifactType.normalized_document, "p", "1", CONFIG_HASH
    )
    assert by_member == by_value
    assert ids.parentless_derived_artifact_id(
        ArtifactType.corpus_manifest, SHA
    ) == ids.parentless_derived_artifact_id("corpus_manifest", SHA)


def test_section_chunk_and_dense_unit_ids() -> None:
    normalized = uuid.UUID("f71e2d7d-99e5-5b81-a17b-ab8d3ff24a96")
    assert ids.section_id_for(normalized, 3) == _u(f"section:{normalized}:3")
    assert str(ids.section_id_for(normalized, 3)) == "6304704d-6257-5dcb-a4b2-65ea51a3c35a"

    chunk = ids.chunk_id_for(normalized, "c2_section_recursive_v1", 120, 980)
    assert chunk == _u(f"chunk:{normalized}:c2_section_recursive_v1:120:980")
    assert str(chunk) == "1f103c8d-d9e0-5f72-a894-5919e91e6ce5"
    assert chunk != ids.chunk_id_for(normalized, "c2_section_recursive_v1", 120, 981)
    assert chunk != ids.chunk_id_for(normalized, "c1_fixed_window_v1", 120, 980)

    dense = ids.dense_unit_id_for(chunk, "planner@0.1.0", 2)
    assert dense == _u(f"dense_unit:{chunk}:planner@0.1.0:2")
    assert str(dense) == "d33abffa-a09b-53ca-8932-8fd1644f8435"


def test_fact_ids_for_a_duration_and_an_instant() -> None:
    duration = ids.fact_id_for(
        "0000029915",
        "us-gaap",
        "Revenues",
        "USD",
        date(2025, 1, 1),
        date(2025, 12, 31),
        ACCESSION,
        EMPTY_DIMS,
    )
    assert duration == _u(
        f"fact:0000029915|us-gaap|Revenues|USD|2025-01-01|2025-12-31|{ACCESSION}|{EMPTY_DIMS}"
    )
    assert str(duration) == "5cf7f9d4-2fe1-55a3-829e-6c10c0f7ec11"

    instant = ids.fact_id_for(
        "0000029915", "us-gaap", "Assets", "USD", None, date(2025, 12, 31), ACCESSION, EMPTY_DIMS
    )
    # (period_start or "") leaves an empty field between the unit and the period end.
    assert instant == _u(f"fact:0000029915|us-gaap|Assets|USD||2025-12-31|{ACCESSION}|{EMPTY_DIMS}")
    assert str(instant) == "a43db09b-077e-5d38-8c29-bcf16fcc4b6a"


@pytest.mark.parametrize(
    "call",
    [
        lambda: ids.issuer_id_for("29915"),  # not zero-padded: would be a different issuer
        lambda: ids.issuer_id_for("0000029915\n"),
        lambda: ids.issuer_id_for("0000000000"),
        lambda: ids.filing_id_for("000119312515118890"),
        lambda: ids.filing_id_for("0001193125-15-118890 "),
        lambda: ids.original_artifact_id(URL, SHA.upper()),
        lambda: ids.derived_artifact_id(uuid.UUID(int=1), "chunk_set", "p", "1", "not-a-hash"),
        lambda: ids.parentless_derived_artifact_id("eval_results", SHA[:-1]),
        lambda: ids.section_id_for(uuid.UUID(int=1), -1),
        lambda: ids.section_id_for(uuid.UUID(int=1), True),
        lambda: ids.chunk_id_for(uuid.UUID(int=1), "c1", 0, -5),
        lambda: ids.dense_unit_id_for(uuid.UUID(int=1), "p", -1),
        lambda: ids.fact_id_for(
            "29915", "us-gaap", "Assets", "USD", None, date(2025, 12, 31), ACCESSION, EMPTY_DIMS
        ),
        lambda: ids.fact_id_for(
            "0000029915", "us-gaap", "Assets", "USD", None, date(2025, 12, 31), ACCESSION, "x"
        ),
        lambda: ids.fact_id_for(
            "0000029915",
            "us-gaap",
            "Assets",
            "USD",
            None,
            datetime(2025, 12, 31, tzinfo=UTC),  # a datetime would add a time to the name
            ACCESSION,
            EMPTY_DIMS,
        ),
    ],
)
def test_id_helpers_reject_malformed_inputs_instead_of_minting_a_wrong_id(call) -> None:
    with pytest.raises(ValueError):
        call()


# --- canonical JSON and hashes -----------------------------------------------------------------


class _Colour(StrEnum):
    red = "red"


class _Shape(ContractModel):
    name: str
    amount: Decimal


def test_canonical_json_rules() -> None:
    value = {
        "b": Decimal("1.50"),
        "a": [date(2025, 1, 2), uuid.UUID(int=1), None, True, 7, "é"],
        "c": {"z": _Colour.red, "y": datetime(2025, 1, 2, 3, 4, 5, tzinfo=UTC)},
    }
    expected = (
        '{"a":["2025-01-02","00000000-0000-0000-0000-000000000001",null,true,7,"é"],'
        '"b":"1.50","c":{"y":"2025-01-02T03:04:05+00:00","z":"red"}}'
    )
    assert ids.canonical_json(value) == expected
    # UTF-8, sorted keys, no insignificant whitespace: the stdlib encoding with those options.
    assert ids.canonical_json({"k": ["é", 1], "a": {"b": None}}) == json.dumps(
        {"k": ["é", 1], "a": {"b": None}}, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    assert ids.canonical_json({}) == "{}"
    assert ids.canonical_json(()) == "[]"


def test_canonical_json_is_independent_of_key_order_and_keeps_decimals_exact() -> None:
    assert ids.canonical_json({"x": 1, "y": 2}) == ids.canonical_json({"y": 2, "x": 1})
    assert ids.canonical_json(Decimal("0.1000000000000000055511151231257827")) == (
        '"0.1000000000000000055511151231257827"'
    )
    assert (
        ids.canonical_json(_Shape(name="n", amount=Decimal("2.5"))) == '{"amount":"2.5","name":"n"}'
    )
    assert ids.canonical_json({_Colour.red: 1, uuid.UUID(int=2): 2}) == (
        '{"00000000-0000-0000-0000-000000000002":2,"red":1}'
    )


@pytest.mark.parametrize(
    "value",
    [
        float("nan"),
        float("inf"),
        Decimal("NaN"),
        {1, 2},
        b"bytes",
        object(),
        {1: "integer key"},
    ],
)
def test_canonical_json_rejects_what_it_cannot_encode_unambiguously(value) -> None:
    with pytest.raises((TypeError, ValueError)):
        ids.canonical_json(value)


def test_canonical_json_rejects_keys_that_collide_after_conversion() -> None:
    key = uuid.UUID(int=2)
    with pytest.raises(ValueError, match="duplicate object key"):
        ids.canonical_json({key: 1, str(key): 2})


def test_sha256_hex_and_dims_hash() -> None:
    assert ids.sha256_hex(b"abc") == hashlib.sha256(b"abc").hexdigest()
    assert ids.sha256_hex("abc") == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )
    assert ids.sha256_hex("é") == hashlib.sha256("é".encode()).hexdigest()

    assert ids.dims_hash() == ids.dims_hash({}) == ids.dims_hash(None) == EMPTY_DIMS
    assert EMPTY_DIMS == hashlib.sha256(b"{}").hexdigest()
    dimensions = {"us-gaap:StatementBusinessSegmentsAxis": "dow:PackagingMember"}
    assert ids.dims_hash(dimensions) == (
        "ef31bec952d9892dbfe23953b03aac788cc543086b235f8f10c1eba8f5b1541b"
    )
    two = {"b:Axis": "b:Member", "a:Axis": "a:Member"}
    assert ids.dims_hash(two) == ids.dims_hash(dict(reversed(list(two.items()))))


def test_calc_key_hashes_the_canonical_json_of_what_determines_the_value() -> None:
    fact_id = uuid.uuid5(NS, "fact:x")
    digest = ids.calc_key(
        metric_id="operating_margin_fy",
        formula_version="1",
        engine_version="cii.finance.engine/1",
        selection_policy=FactSelectionPolicy.latest_annual_report_basis,
        inputs=[("op_income", fact_id), ("revenue", None)],
    )
    text = (
        '{"engine_version":"cii.finance.engine/1","formula_version":"1",'
        f'"inputs":[["op_income","{fact_id}"],["revenue",null]],'
        '"metric_id":"operating_margin_fy","params":{},'
        '"selection_policy":"latest_annual_report_basis"}'
    )
    assert digest == hashlib.sha256(text.encode()).hexdigest()
    assert digest == "86c48622ea26d4f9fe9c9206aa3ab1a990a5fd2c318b901063811b500348e16a"

    base = {
        "metric_id": "m",
        "formula_version": "1",
        "engine_version": "e",
        "selection_policy": "latest_filed",
    }
    ordered = ids.calc_key(**base, inputs=[("a", "x"), ("b", "y")])
    assert ordered != ids.calc_key(**base, inputs=[("b", "y"), ("a", "x")])  # inputs are ordered
    assert ordered != ids.calc_key(**base, inputs=[("a", "x"), ("b", "y")], params={"k": "v"})
    assert ordered == ids.calc_key(**base, inputs=[("a", "x"), ("b", "y")], params={})
    assert ids.calc_key(**{**base, "selection_policy": "latest_filed"}, inputs=[]) == ids.calc_key(
        **{**base, "selection_policy": FactSelectionPolicy.latest_filed}, inputs=[]
    )


# --- SEC identifier normalizers ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (29915, "0000029915"),
        ("29915", "0000029915"),
        ("0000029915", "0000029915"),
        (" 1751788 ", "0001751788"),
        (1, "0000000001"),
        (9999999999, "9999999999"),
    ],
)
def test_cik10_normalizes_strings_and_integers(value: str | int, expected: str) -> None:
    assert ids.cik10(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "",
        " ",
        "0",
        "0000000000",
        0,
        -1,
        True,
        False,
        "12345678901",
        10**10,
        "29a15",
        "２９９１５",
        "2 9915",
        "+29915",
        29915.0,
        None,
        b"29915",
    ],
)
def test_cik10_rejects_everything_else_with_value_error(value: object) -> None:
    with pytest.raises(ValueError):
        ids.cik10(value)  # type: ignore[arg-type]


def test_cik_int_and_accession_nodash() -> None:
    assert ids.cik_int("0000029915") == 29915
    assert ids.cik_int("0001122304") == 1122304
    assert ids.accession_nodash("0001193125-15-118890") == "000119312515118890"
    for bad in ("29915", "0000000000", "000002991x"):
        with pytest.raises(ValueError):
            ids.cik_int(bad)
    for bad in ("000119312515118890", "0001193125-15-11889", "0001193125-15-118890\n"):
        with pytest.raises(ValueError):
            ids.accession_nodash(bad)


def test_compiled_patterns_are_the_normative_ones() -> None:
    assert ids.CIK_RE.pattern == r"^[0-9]{10}$"
    assert ids.ACCESSION_RE.pattern == r"^[0-9]{10}-[0-9]{2}-[0-9]{6}$"
    assert ids.SHA256_RE.pattern == r"^[0-9a-f]{64}$"
