"""Documents, dense units, retrieval, evidence and citations (F §4.6, §4.7; I §3; H §8)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from cii.contracts.base import ContractModel, VerbatimContractModel
from cii.contracts.citations import (
    CandidateCitation,
    Citation,
    CitationReport,
    CitationValidation,
    DraftAnswer,
    DraftSentence,
)
from cii.contracts.documents import (
    Chunk,
    ChunkSetSummary,
    ChunkText,
    DenseUnit,
    DenseUnitPlan,
    DocumentSection,
    IngestOptions,
    IngestOutcome,
    Locator,
)
from cii.contracts.enums import DenseUnitReason, ErrorCode, EvidenceKind
from cii.contracts.ids import dense_unit_id_for, issuer_id_for, sha256_hex
from cii.contracts.retrieval import (
    EvidenceItem,
    RetrievalFilters,
    RetrievalRequest,
    RetrievedChunk,
)
from tests.unit.contracts.builders import (
    CIK_A,
    CIK_B,
    NOW,
    SHA,
    U1,
    U2,
    U3,
    U4,
    calculation,
    citation_kwargs,
    fact,
    issuer_ref,
    locator,
    retrieved_chunk_kwargs,
)
from tests.unit.contracts.test_issuer_availability import _entry

# --- documents ---------------------------------------------------------------------------------


def _section(**overrides: Any) -> DocumentSection:
    values: dict[str, Any] = {
        "section_id": U1,
        "filing_id": U2,
        "source_artifact_id": U3,
        "normalized_artifact_id": U4,
        "section_code": "10K.ITEM_1A",
        "section_title": "Risk Factors",
        "ordinal": 0,
        "char_start": 0,
        "char_end": 5000,
        "anchor_id": None,
        "page_hint": None,
        "heading_path": ["Part I"],
        "text_sha256": SHA,
        "char_count": 5000,
        "token_estimate": 1100,
        "extraction_method": "item_heading_regex",
        "extraction_confidence": "high",
        "flags": [],
        "parser_name": "tenk_sectioner",
        "parser_version": "1.0.0",
    }
    values.update(overrides)
    return DocumentSection(**values)


def _chunk(**overrides: Any) -> Chunk:
    values: dict[str, Any] = {
        "chunk_id": U3,
        "section_id": U1,
        "filing_id": U2,
        "source_artifact_id": U3,
        "normalized_artifact_id": U4,
        "chunk_set_artifact_id": U1,
        "chunker_id": "c2_section_recursive_v1",
        "ordinal_in_section": 0,
        "char_start": 120,
        "char_end": 980,
        "content_type": "narrative",
        "text_sha256": SHA,
        "embed_text_sha256": SHA,
        "token_estimate": 190,
        "locator": locator(),
        "duplicate_of_chunk_id": None,
    }
    values.update(overrides)
    return Chunk(**values)


def test_sections_and_chunks_have_ordered_offsets() -> None:
    assert _section().ordinal == 0
    assert _chunk().locator.crosses_section is False
    for overrides in (
        {"char_end": 0},
        {"char_start": -1},
        {"ordinal": -1},
        {"section_title": "x" * 301},
    ):
        with pytest.raises(ValidationError):
            _section(**overrides)
    for overrides in ({"char_end": 120}, {"char_end": 100}, {"content_type": "image"}):
        with pytest.raises(ValidationError):
            _chunk(**overrides)
    with pytest.raises(ValidationError):
        locator(char_start=-1)


def test_chunk_text_is_kept_verbatim() -> None:
    # Offsets and SHA-256 refer to the exact text: stripping it would break both.
    text = "\n  Feedstock costs may fluctuate.  \n"
    chunk_text = ChunkText(chunk_id=U3, text=text, embed_text="Item 1A\n" + text)
    assert chunk_text.text == text
    assert sha256_hex(chunk_text.text) == sha256_hex(text)
    assert issubclass(ChunkText, VerbatimContractModel)
    assert VerbatimContractModel.model_config["str_strip_whitespace"] is False
    # Still an immutable, closed contract model ...
    assert VerbatimContractModel.model_config["frozen"] is True
    assert VerbatimContractModel.model_config["extra"] == "forbid"
    with pytest.raises(ValidationError):
        ChunkText(chunk_id=U3, text=text, embed_text=text, extra=1)
    # ... while the general base keeps stripping, as F §4.1 specifies.
    assert ContractModel.model_config["str_strip_whitespace"] is True
    assert DraftSentence(index=0, text="  padded  ").text == "padded"


def test_ingest_options_defaults_are_the_f_defaults_and_not_shared() -> None:
    options = IngestOptions()
    assert options.chunker_ids == [
        "c1_fixed_window_v1",
        "c2_section_recursive_v1",
        "c3_section_paragraph_table_v1",
    ]
    assert options.exhibit_type_patterns == [r"^EX-99(\.[0-9]+)?$", r"^EX-13$"]
    assert options.force_refetch is False
    assert IngestOptions().chunker_ids is not options.chunker_ids
    summary = ChunkSetSummary(
        filing_id=U2,
        chunker_id="c2_section_recursive_v1",
        chunk_set_artifact_ids=[U1],
        chunk_count=42,
    )
    outcome = IngestOutcome(
        filing_id=U2,
        stage_status={
            "fetch": "succeeded",
            "parse": "succeeded",
            "validate": "failed",
            "index": "skipped",
        },
        last_successful_stage="parse",
        original_artifact_ids=[U3],
        normalized_artifact_ids=[U4],
        chunk_sets=[summary],
        error_code=ErrorCode.PARSE_SECTION_LOW_CONFIDENCE,
    )
    assert outcome.stage_status.validate == "failed"


# --- dense units (proposed; D06 gates open) ----------------------------------------------------

PLANNER = "planner@0.1.0"


def _unit(ordinal: int, start: int, end: int, **overrides: Any) -> DenseUnit:
    text = f"unit {ordinal} text"
    values: dict[str, Any] = {
        "dense_unit_id": dense_unit_id_for(U3, PLANNER, ordinal),
        "chunk_id": U3,
        "ordinal": ordinal,
        "planner_version": PLANNER,
        "span_start": start,
        "span_end": end,
        "input_text": text,
        "input_sha256": sha256_hex(text),
        "token_count": 4,
    }
    values.update(overrides)
    return DenseUnit(**values)


def _plan(**overrides: Any) -> DenseUnitPlan:
    values: dict[str, Any] = {
        "chunk_id": U3,
        "planner_version": PLANNER,
        "serializer_version": "serializer@0.1.0",
        "tokenizer_id": "BAAI/bge-small-en-v1.5@pinned",
        "token_budget": 400,
        "status": "planned",
        "reason": "ok",
        "units": [_unit(0, 0, 300), _unit(1, 300, 610), _unit(2, 610, 860)],
    }
    values.update(overrides)
    return DenseUnitPlan(**values)


def test_a_planned_dense_unit_plan() -> None:
    plan = _plan()
    assert plan.reason is DenseUnitReason.ok
    assert [unit.ordinal for unit in plan.units] == [0, 1, 2]
    assert _plan(units=[_unit(0, 0, 860)]).units[0].span_end == 860  # one unit: the chunk fits
    assert plan.units[1].dense_unit_id == dense_unit_id_for(U3, PLANNER, 1)
    # The serialized input is verbatim: its hash is over exactly this text.
    padded = _unit(0, 0, 10, input_text=" header\nrow ", input_sha256=sha256_hex(" header\nrow "))
    assert padded.input_text == " header\nrow "


@pytest.mark.parametrize(
    "overrides",
    [
        {"reason": "over_limit_no_safe_split"},  # planned <=> reason ok
        {"units": []},  # planned needs units
        {"units": [_unit(1, 0, 300), _unit(2, 300, 610)]},  # ordinals must start at 0
        {"units": [_unit(0, 0, 300), _unit(2, 300, 610)]},  # ... and be consecutive
        {"units": [_unit(1, 300, 610), _unit(0, 0, 300)]},  # ... and in order
        {"units": [_unit(0, 0, 300), _unit(1, 310, 610)]},  # a gap between spans
        {"units": [_unit(0, 0, 300), _unit(1, 290, 610)]},  # overlapping spans
        {"units": [_unit(0, 0, 300, chunk_id=U1)]},  # a unit of another chunk
        {"units": [_unit(0, 0, 300, planner_version="planner@9")]},
        {"token_budget": 0},
        {"status": "partial"},  # no partial readiness
    ],
)
def test_a_planned_plan_must_be_well_formed(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _plan(**overrides)


def test_an_unprocessable_plan_has_a_reason_and_no_units() -> None:
    for reason in DenseUnitReason:
        if reason is DenseUnitReason.ok:
            continue
        plan = _plan(status="unprocessable", reason=reason, units=[])
        assert plan.units == []
    # Before the owner approves a token budget, nothing can be planned.
    _plan(
        status="unprocessable",
        reason="token_budget_not_approved",
        units=[],
        token_budget=None,
        tokenizer_id=None,
    )
    with pytest.raises(ValidationError, match="unprocessable"):
        _plan(status="unprocessable", reason="ok", units=[])
    with pytest.raises(ValidationError, match="unprocessable"):
        _plan(status="unprocessable", reason="over_limit_table_row")  # keeps a truncated subset


def test_dense_unit_spans_are_half_open_and_not_empty() -> None:
    for start, end in ((10, 10), (10, 5)):
        with pytest.raises(ValidationError):
            _unit(0, start, end)
    with pytest.raises(ValidationError):
        DenseUnit(**{**_unit(0, 0, 5).model_dump(), "ordinal": -1})
    with pytest.raises(ValidationError):
        _unit(0, -1, 5)
    with pytest.raises(ValidationError):
        _unit(0, 0, 5, input_sha256="nothex")


# --- retrieval ---------------------------------------------------------------------------------

ISSUERS = [issuer_id_for(CIK_A)]


def test_retrieval_filters_require_issuers_and_ordered_ranges() -> None:
    filters = RetrievalFilters(issuer_ids=ISSUERS)
    assert filters.include_amendments is True and filters.form_families is None
    RetrievalFilters(
        issuer_ids=ISSUERS,
        filing_date_from=date(2025, 1, 1),
        filing_date_to=date(2025, 1, 1),  # an equal bound is a valid one-day range
        report_period_from=date(2024, 12, 31),
        report_period_to=date(2025, 12, 31),
        form_families=["10-K", "10-Q"],
    )
    RetrievalFilters(issuer_ids=ISSUERS, filing_date_to=date(2020, 1, 1))  # open-ended
    with pytest.raises(ValidationError, match="filing_date_to"):
        RetrievalFilters(
            issuer_ids=ISSUERS, filing_date_from=date(2025, 6, 1), filing_date_to=date(2025, 5, 31)
        )
    with pytest.raises(ValidationError, match="report_period_to"):
        RetrievalFilters(
            issuer_ids=ISSUERS,
            report_period_from=date(2025, 12, 31),
            report_period_to=date(2024, 12, 31),
        )
    with pytest.raises(ValidationError):
        RetrievalFilters(issuer_ids=[])  # there is no unscoped retrieval (H §4.3)
    with pytest.raises(ValidationError):
        RetrievalFilters(issuer_ids=[UUID(int=n) for n in range(13)])


def test_retrieval_request_defaults_and_bounds() -> None:
    request = RetrievalRequest(query_text="feedstock cost risk", filters={"issuer_ids": ISSUERS})
    assert (request.mode, request.dense_k, request.lexical_k, request.final_k, request.rrf_k) == (
        "hybrid",
        40,
        40,
        8,
        60,
    )
    assert request.per_issuer_min == 0 and request.collapse_duplicates and request.index_id is None
    for overrides in (
        {"query_text": ""},
        {"query_text": "x" * 1001},
        {"mode": "semantic"},
        {"dense_k": 201},
        {"lexical_k": 0},
        {"final_k": 31},
        {"rrf_k": 0},
        {"per_issuer_min": 6},
        {"index_id": "C2-V1"},
    ):
        with pytest.raises(ValidationError):
            RetrievalRequest(**{**request.model_dump(), **overrides})


def test_retrieved_chunk_keeps_text_verbatim_and_names_co_issuers() -> None:
    chunk = RetrievedChunk(**retrieved_chunk_kwargs(text="  indented table row  "))
    assert chunk.text == "  indented table row  "
    assert chunk.co_issuers == []
    joint = RetrievedChunk(
        **retrieved_chunk_kwargs(co_issuers=[issuer_ref(CIK_B, "Co-registrant")])
    )
    assert joint.co_issuers[0].cik == CIK_B
    with pytest.raises(ValidationError):
        RetrievedChunk(**retrieved_chunk_kwargs(injection_risk="medium"))


def test_evidence_item_has_exactly_one_payload_matching_its_kind() -> None:
    chunk = RetrievedChunk(**retrieved_chunk_kwargs())
    assert EvidenceItem(label="E1", kind="chunk", chunk=chunk).kind is EvidenceKind.chunk
    assert EvidenceItem(label="E2", kind="fact", fact=fact()).fact is not None
    assert EvidenceItem(label="E3", kind="calculation", calculation=calculation()).calculation
    assert EvidenceItem(label="E4", kind="catalogue", catalogue=_entry()).catalogue is not None
    for bad in (
        {"label": "E1", "kind": "chunk"},  # no payload
        {"label": "E1", "kind": "chunk", "fact": fact()},  # payload of another kind
        {"label": "E1", "kind": "fact", "fact": fact(), "chunk": chunk},  # two payloads
        {"label": "E1", "kind": "catalogue", "calculation": calculation()},
    ):
        with pytest.raises(ValidationError, match="exactly one payload"):
            EvidenceItem(**bad)
    with pytest.raises(ValidationError):
        EvidenceItem(label="E0000", kind="chunk", chunk=chunk)


# --- citations ---------------------------------------------------------------------------------

NO_URL = {"sec_document_url": None, "sec_filing_index_url": None}
UNVERIFIED = {"status": "valid", "checks": {}, "errors": ["CITATION_URL_UNVERIFIED"]}
FACT = {
    "kind": "fact",
    "quote_excerpt": None,
    "chunk_id": None,
    "fact_id": U1,
    "section_code": None,
}
CATALOGUE = {
    "kind": "catalogue",
    "accession_number": None,
    "form": None,
    "filing_date": None,
    "report_period_end": None,
    "section_code": None,
    "section_title": None,
    "anchor_id": None,
    "quote_excerpt": None,
    "chunk_id": None,
    "catalogue_checked_at": NOW,
    **NO_URL,
}


def test_a_chunk_citation() -> None:
    citation = Citation(**citation_kwargs())
    assert citation.kind is EvidenceKind.chunk and citation.joint_filers == []
    assert citation.validation == CitationValidation(status="valid", checks={"V1": True}, errors=[])
    joint = Citation(**citation_kwargs(joint_filers=[issuer_ref(CIK_B)]))
    assert joint.joint_filers[0].cik == CIK_B


@pytest.mark.parametrize(
    "overrides",
    [
        {"accession_number": None},
        {"form": None},
        {"filing_date": None},
        {"sec_document_url": None},  # a chunk always comes from a verified archive path
        {"sec_filing_index_url": None},
        {"citation_no": 0},
        {"evidence_label": "X1"},
        {"quote_excerpt": "x" * 301},
        {"sec_document_url": "https://example.com/a.htm"},  # the model never supplies URLs
    ],
)
def test_chunk_citation_rules(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Citation(**citation_kwargs(**overrides))


def test_fact_and_calculation_citations() -> None:
    fact_citation = Citation(**citation_kwargs(**FACT))
    assert fact_citation.fact_id == U1
    calc = Citation(
        **citation_kwargs(**{**FACT, "kind": "calculation", "fact_id": None, "calc_id": U2})
    )
    assert calc.calc_id == U2
    # H §8.2 V4a: the basis filing's archive CIK is not verified -> no URL, and the warning code.
    unverified = Citation(**citation_kwargs(**FACT, **NO_URL, validation=UNVERIFIED))
    assert unverified.sec_filing_index_url is None
    assert ErrorCode.CITATION_URL_UNVERIFIED in unverified.validation.errors
    for overrides in (
        {**FACT, **NO_URL},  # no URL but no warning code
        {**FACT, "validation": UNVERIFIED},  # flagged unverified but carries URLs
        {**FACT, "quote_excerpt": "a quote"},  # quotes are verbatim chunk text only
        {**FACT, "form": None},
    ):
        with pytest.raises(ValidationError):
            Citation(**citation_kwargs(**overrides))


def test_a_catalogue_citation_cites_the_check_time_and_no_url() -> None:
    citation = Citation(**citation_kwargs(**CATALOGUE))
    assert citation.catalogue_checked_at == NOW and citation.accession_number is None
    for overrides in (
        {**CATALOGUE, "catalogue_checked_at": None},
        {**CATALOGUE, "sec_filing_index_url": citation_kwargs()["sec_filing_index_url"]},
        {**CATALOGUE, "sec_document_url": citation_kwargs()["sec_document_url"]},
        {**CATALOGUE, "quote_excerpt": "a quote"},
        {**CATALOGUE, "catalogue_checked_at": datetime(2026, 11, 25)},  # naive
    ):
        with pytest.raises(ValidationError):
            Citation(**citation_kwargs(**overrides))


def _candidate(**overrides: Any) -> CandidateCitation:
    values = citation_kwargs(**overrides)
    del values["citation_no"], values["validation"]
    return CandidateCitation(sentence_indexes=[0, 2], **values)


def test_candidate_citations_follow_the_same_kind_rules_before_validation() -> None:
    candidate = _candidate()
    assert candidate.sentence_indexes == [0, 2]
    assert set(CandidateCitation.model_fields) == (
        set(Citation.model_fields) - {"citation_no", "validation"} | {"sentence_indexes"}
    )
    # A candidate has no validation yet, so a fact candidate may lack URLs without a warning code.
    assert _candidate(**FACT, **NO_URL).sec_filing_index_url is None
    assert _candidate(**CATALOGUE).kind is EvidenceKind.catalogue
    for overrides in ({"form": None}, {"sec_document_url": None}, {**FACT, "quote_excerpt": "q"}):
        with pytest.raises(ValidationError):
            _candidate(**overrides)
    with pytest.raises(ValidationError):
        CandidateCitation(sentence_indexes=[], **{
            key: value for key, value in citation_kwargs().items()
            if key not in ("citation_no", "validation")
        })  # fmt: skip


def test_draft_answer_and_citation_report() -> None:
    draft = DraftAnswer(
        strategy="P3",
        text="Revenue rose [E1]. Margins fell [E2][E9999].",
        sentences=[
            DraftSentence(index=0, text="Revenue rose [E1].", labels=["E1"]),
            # labels are kept as the model wrote them, including an unknown or malformed one
            DraftSentence(index=1, text="Margins fell [E2][E9999].", labels=["E2", "E9999"]),
        ],
        limitations=[],
    )
    assert draft.sentences[1].labels == ["E2", "E9999"]
    assert DraftSentence(index=3, text="No label.").labels == []
    with pytest.raises(ValidationError):
        DraftSentence(index=-1, text="x")
    with pytest.raises(ValidationError):
        DraftAnswer(strategy="P4", text="x", sentences=[], limitations=[])
    report = CitationReport(
        citations=[Citation(**citation_kwargs())],
        invalid_labels=["E9999"],
        uncited_sentences=[],
        unsupported_numbers=[],
        violations=[ErrorCode.CITATION_LABEL_UNKNOWN],
    )
    assert report.violations == [ErrorCode.CITATION_LABEL_UNKNOWN]
    assert Locator.model_validate(locator().model_dump()) == locator()
