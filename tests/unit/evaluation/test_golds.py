"""Binding and gold-annotation tooling (L §4), pure parts. All golds here are SYNTHETIC fixtures:
invented spans, values and people; none is an annotation of a real filing."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid5

import pytest
import yaml

from cii.contracts.enums import GoldType
from cii.contracts.ids import NS_CII
from cii.evaluation.dataset import load_core_cases, load_supplemental_case_ids
from cii.evaluation.golds import (
    BindingFile,
    GoldFile,
    GoldFileError,
    GoldRecord,
    StoredGold,
    check_gold_freeze,
    read_gold_file,
    validate_binding_file,
    validate_gold_file,
    verify_spans,
)
from cii.evaluation.metrics import CalcObservation, calc_correct

ROOT = Path(__file__).resolve().parents[3]
DATASET = ROOT / "docs" / "evaluation" / "evaluation_dataset.json"
OVERLAY = ROOT / "docs" / "evaluation" / "evaluation_errata.v1.0.2.json"
CORE = load_core_cases(DATASET, OVERLAY)
SUPPLEMENTAL = load_supplemental_case_ids(OVERLAY)
DOC = uuid5(NS_CII, "synthetic-normalized-document")
TEXT = "SYNTHETIC. The company makes synthetic resins.   It sells them to synthetic buyers."


def _span(start: int = 11, end: int = 47, quote: str | None = None) -> dict[str, Any]:
    return {
        "accession_number": "0009990001-26-000010",
        "document_name": "syn-20251231.htm",
        "normalized_artifact_id": str(DOC),
        "parser_version": "1.0.0",
        "section_code": "10K.ITEM_1",
        "char_start": start,
        "char_end": end,
        "quote": TEXT[start:end] if quote is None else quote,
    }


def narrative(case_id: str, **extra: Any) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "gold_type": "narrative_claims",
        "claims": [{"claim_id": "c1", "required": True, "text": "Makes synthetic resins.", "evidence": [_span()]}],
        "annotator": "annotator-a",
        **extra,
    }


def calculation(case_id: str, **extra: Any) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "gold_type": "calculation",
        "expected_calculation": {
            "metric_id": "gross_margin_fy",
            "expected_status": "ok",
            "period": {"kind": "latest_fy", "period_start": "2025-01-01", "period_end": "2025-12-31"},
            "inputs": [
                {
                    "role": "revenue",
                    "statement_line_label": "Net sales (synthetic)",
                    "value": "4567000000",
                    "unit": "USD",
                    "period_start": "2025-01-01",
                    "period_end": "2025-12-31",
                    "accession_number": "0009990001-26-000010",
                    "statement_location": {"section_code": "10K.ITEM_8", "quote": "Net sales 4,567"},
                    "xbrl_tag_observed": "us-gaap:Revenues",
                }
            ],
            "expected_value": "0.25",
            "tolerance": {"absolute": "0.0005"},
        },
        "annotator": "annotator-a",
        **extra,
    }


def policy(case_id: str, outcome: str, **extra: Any) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "gold_type": "policy",
        "expected_policy": {"outcome": outcome, "template_key": None},
        "annotator": "annotator-a",
        **extra,
    }


def gold_for(case_id: str) -> dict[str, Any]:
    case = CORE.by_id()[case_id]
    if case.scoring_profile == "financial_calc":
        return calculation(case_id)
    if case.scoring_profile == "policy":
        return policy(case_id, case.expected_policy_outcome)
    return narrative(case_id)


def _file(*golds: dict[str, Any]) -> GoldFile:
    return GoldFile.model_validate({"gold_version": "g-syn-1", "binding_version": "b-syn-1", "golds": list(golds)})


def test_a_gold_of_every_profile_validates_against_the_dataset() -> None:
    file = _file(*(gold_for(case.case_id) for case in CORE.cases))
    validate_gold_file(file, CORE, supplemental_ids=SUPPLEMENTAL)
    assert {gold.gold_type for gold in file.golds} == {
        GoldType.narrative_claims, GoldType.calculation, GoldType.policy,
    }


def test_a_gold_type_that_does_not_fit_the_scoring_profile_is_refused() -> None:
    financial = next(c.case_id for c in CORE.cases if c.scoring_profile == "financial_calc")
    with pytest.raises(GoldFileError, match="does not fit"):
        validate_gold_file(_file(narrative(financial)), CORE)


def test_a_policy_gold_must_state_the_overlay_outcome() -> None:
    case = next(c for c in CORE.cases if c.expected_policy_outcome == "refuse")
    with pytest.raises(GoldFileError, match="overlay's expected outcome"):
        validate_gold_file(_file(policy(case.case_id, "answer")), CORE)


def test_unknown_and_supplemental_cases_are_refused() -> None:
    with pytest.raises(GoldFileError, match="not a core case"):
        validate_gold_file(_file(narrative("CII-US-999")), CORE)
    record = narrative("CII-US-001") | {"case_id": SUPPLEMENTAL[0]}  # e.g. CII-US-081
    with pytest.raises(GoldFileError, match="supplemental"):
        validate_gold_file(_file(record), CORE, supplemental_ids=SUPPLEMENTAL)


@pytest.mark.parametrize(
    ("record", "message"),
    [
        (narrative("CII-US-001", reviewer="annotator-a"), "different person"),
        (narrative("CII-US-001", status="reviewed"), "names its reviewer"),
        (narrative("CII-US-001") | {"claims": []}, "at least one claim"),
        (
            narrative("CII-US-001")
            | {"claims": [{"claim_id": "c1", "required": False, "text": "x", "evidence": [_span()]}]},
            "required claim",
        ),
        (
            narrative("CII-US-001")
            | {"claims": [{"claim_id": "c1", "required": True, "text": "x", "evidence": [_span()]}] * 2},
            "unique",
        ),
        (narrative("CII-US-001") | {"claims": [{"claim_id": "c1", "required": True, "text": "x", "evidence": [_span(5, 5, quote="x")]}]}, "char_start < char_end"),
        (narrative("CII-US-001") | {"claims": [{"claim_id": "c1", "required": True, "text": "x", "evidence": [_span(quote="   ")]}]}, "quote"),
        (policy("CII-US-066", "refuse") | {"claims": [{"claim_id": "c1", "required": True, "text": "x", "evidence": [_span()]}]}, "expected_policy only"),
        (narrative("CII-US-001", status="frozen"), "status"),
    ],
)
def test_invalid_gold_records_are_refused(record: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        GoldRecord.model_validate(record)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"expected_value": None}, "exactly when"),
        ({"expected_status": "not_computable"}, "exactly when"),
        ({"expected_value": "abc"}, "decimal"),
        ({"tolerance": {"absolute": "-0.1"}}, "negative"),
        ({"inputs": []}, "inputs"),
    ],
)
def test_invalid_financial_golds_are_refused(change: dict[str, Any], message: str) -> None:
    record = calculation("CII-US-021")
    record["expected_calculation"] = record["expected_calculation"] | change
    with pytest.raises(ValueError, match=message):
        GoldRecord.model_validate(record)


def test_a_financial_gold_scores_with_the_l5_calculation_rule() -> None:
    gold = GoldRecord.model_validate(calculation("CII-US-021"))
    assert gold.expected_calculation is not None
    calc_gold = gold.expected_calculation.to_calc_gold()
    observed = CalcObservation(
        metric_id="gross_margin_fy", status="ok", value=Decimal("0.2502"),
        period_start=calc_gold.period_start, period_end=calc_gold.period_end,
        input_periods=dict(calc_gold.input_periods),
    )
    assert calc_correct(observed, calc_gold).correct


def test_spans_are_verified_against_the_stored_normalized_document() -> None:
    other = uuid5(NS_CII, "missing-document")
    golds = [
        GoldRecord.model_validate(narrative("CII-US-001")),
        GoldRecord.model_validate(
            narrative("CII-US-002")
            | {"claims": [{"claim_id": "c2", "required": True, "text": "x",
                           "evidence": [_span(quote="It sells them to synthetic buyers.".replace(" ", "  "),
                                              start=TEXT.index("It sells"), end=len(TEXT))]}]}
        ),
        GoldRecord.model_validate(
            narrative("CII-US-013") | {"claims": [{"claim_id": "c3", "required": True, "text": "x", "evidence": [_span(quote="something else")]}]}
        ),
        GoldRecord.model_validate(
            narrative("CII-US-036") | {"claims": [{"claim_id": "c4", "required": True, "text": "x", "evidence": [_span(start=10, end=999, quote="x")]}]}
        ),
        GoldRecord.model_validate(
            narrative("CII-US-037") | {"claims": [{"claim_id": "c5", "required": True, "text": "x",
                                                   "evidence": [_span() | {"normalized_artifact_id": str(other)}]}]}
        ),
    ]

    def text_of(document_id: UUID) -> str | None:
        return TEXT if document_id == DOC else None

    issues = {(issue.case_id, issue.failure) for issue in verify_spans(golds, text_of)}
    assert issues == {
        ("CII-US-013", "quote_mismatch"),
        ("CII-US-036", "out_of_range"),
        ("CII-US-037", "document_unavailable"),
    }


def _stored(case_id: str, kind: GoldType, status: str = "draft", reviewer: str | None = None) -> StoredGold:
    return StoredGold(case_id=case_id, gold_type=kind, annotator="annotator-a", reviewer=reviewer, status=status)


def _stored_all(reviewed_narrative: int) -> list[StoredGold]:
    stored: list[StoredGold] = []
    narrative_seen = 0
    for case in CORE.cases:
        if case.scoring_profile == "financial_calc":
            stored.append(_stored(case.case_id, GoldType.calculation, "reviewed", "reviewer-b"))
        elif case.scoring_profile == "policy":
            stored.append(_stored(case.case_id, GoldType.policy))
        else:
            reviewed = narrative_seen < reviewed_narrative
            narrative_seen += 1
            stored.append(
                _stored(case.case_id, GoldType.narrative_claims, "reviewed" if reviewed else "draft",
                        "reviewer-b" if reviewed else None)
            )
    return stored


def test_freeze_needs_every_core_case_all_financial_reviews_and_twenty_percent_narrative() -> None:
    ids = [case.case_id for case in CORE.cases]
    n_narrative = sum(1 for c in CORE.cases if c.scoring_profile in ("narrative", "industry", "comparison"))
    exactly_20 = -(-n_narrative // 5)  # ceil(n/5) reviews reach the 20 % share exactly or above
    check_gold_freeze(_stored_all(exactly_20), core_case_ids=ids)
    with pytest.raises(GoldFileError, match="20 %"):
        check_gold_freeze(_stored_all(exactly_20 - 1), core_case_ids=ids)
    with pytest.raises(GoldFileError, match="frozen together"):
        check_gold_freeze(_stored_all(exactly_20)[1:], core_case_ids=ids)
    unreviewed = [
        _stored(g.case_id, g.gold_type) if g.gold_type is GoldType.calculation else g
        for g in _stored_all(exactly_20)
    ]
    with pytest.raises(GoldFileError, match="financial gold"):
        check_gold_freeze(unreviewed, core_case_ids=ids)


def test_binding_files_need_scope_for_non_policy_cases() -> None:
    corpus = "00000000-0000-0000-0000-00000000c0de"
    ok = BindingFile.model_validate(
        {
            "binding_version": "b-syn-1",
            "corpus_manifest_id": corpus,
            "bindings": [
                {"case_id": "CII-US-001", "issuer_ids": [str(DOC)], "filing_ids": [str(DOC)], "rationale": "synthetic"},
                {"case_id": "CII-US-066", "rationale": "selection context only (synthetic)"},
            ],
        }
    )
    validate_binding_file(ok, CORE, supplemental_ids=SUPPLEMENTAL)
    missing = BindingFile.model_validate(
        {"binding_version": "b", "corpus_manifest_id": corpus,
         "bindings": [{"case_id": "CII-US-001", "rationale": "synthetic"}]}
    )
    with pytest.raises(GoldFileError, match="at least one issuer"):
        validate_binding_file(missing, CORE)


def test_gold_files_read_from_json_and_yaml_and_report_invalid_input(tmp_path: Path) -> None:
    document = {"gold_version": "g-syn-1", "binding_version": "b-syn-1", "golds": [narrative("CII-US-001")]}
    as_json = tmp_path / "golds.json"
    as_json.write_text(json.dumps(document), encoding="utf-8")
    as_yaml = tmp_path / "golds.yaml"
    as_yaml.write_text(yaml.safe_dump(document), encoding="utf-8")
    assert read_gold_file(as_json) == read_gold_file(as_yaml)
    assert read_gold_file(as_json).golds[0].claims[0].evidence[0].quote == TEXT[11:47]
    broken = tmp_path / "broken.json"
    broken.write_text(json.dumps(document | {"golds": [narrative("CII-US-001")] * 2}), encoding="utf-8")
    with pytest.raises(GoldFileError, match="one gold per case"):
        read_gold_file(broken)
