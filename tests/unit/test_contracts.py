"""Contract fidelity: enums, identifiers, warning texts and limits match the architecture documents."""

from __future__ import annotations

import re
from datetime import date
from uuid import UUID, uuid5

import pytest
from pydantic import ValidationError

from cii.contracts import CONTRACT_VERSION, enums
from cii.contracts.agent import (
    DISCLAIMER,
    INDUSTRY_SCOPE_MAX_ISSUERS,
    QUESTION_MAX_CHARS,
    SELECTION_MAX_ISSUERS,
    industry_final_k,
)
from cii.contracts.calc import CalcInput
from cii.contracts.citations import Citation, CitationValidation
from cii.contracts.enums import CitationValidationStatus, EvidenceKind, WarningCode
from cii.contracts.ids import NS_CII, filing_id_for, issuer_id_for
from cii.contracts.issuer import IssuerRef
from cii.contracts.warning_texts import AVAILABILITY_REASON_TEXTS, WARNING_TEXTS, warning
from tests.conftest import ARCH

CONVENTIONS = (ARCH / "00_CONVENTIONS_AND_GLOSSARY.md").read_text(encoding="utf-8")
UI_SPEC = (ARCH / "J_UI_INFORMATION_ARCHITECTURE.md").read_text(encoding="utf-8")


def _doc_values(enum_name: str) -> set[str]:
    row = next(line for line in CONVENTIONS.splitlines() if line.startswith(f"| `{enum_name}` |"))
    cell = row.split("|")[2]
    return {t for t in re.findall(r"`([^`]+)`", cell) if "." not in t and " " not in t}


@pytest.mark.parametrize(
    ("enum_cls", "extra_doc_tokens"),
    [
        (enums.IndustryClassification, set()),
        (enums.BusinessCategory, set()),
        (enums.DecisionBasis, set()),
        (enums.SecReportingStatus, set()),
        (enums.ExchangeListingStatus, set()),
        (enums.DataTier, set()),
        (enums.PublishedTier, set()),
        (enums.DownloadTestStatus, set()),
        (enums.CompanyFactsStatus, set()),
        (enums.ConsistencyStatus, set()),
        (enums.ExpectedCoverageStatus, set()),
        (enums.AvailabilityReason, set()),
        (enums.FormFamily, set()),
        (enums.StageStatus, set()),
        (enums.ArchiveCikStatus, set()),
        (enums.ArtifactStatus, set()),
        (enums.ChunkContentType, set()),
        (enums.Confidence, set()),
        (enums.PeriodType, set()),
        (enums.FactSourceKind, set()),
        (enums.FactStatus, set()),
        (enums.PeriodBasis, {"TTM"}),  # TTM reserved, not implemented in MVP
        (enums.PeriodSpecKind, set()),
        (enums.FactSelectionPolicy, set()),
        (enums.CalcStatus, set()),
        (enums.JobType, set()),
        (enums.JobStatus, set()),
        (enums.Intent, set()),
        (enums.PolicyDecision, set()),
        (enums.RunStatus, {"running"}),  # database-only in-progress value
        (enums.EvidenceKind, set()),
        (enums.CitationValidationStatus, set()),
        (enums.GraphNode, set()),
        (enums.ChatSessionStatus, set()),
    ],
)
def test_enum_values_match_conventions(enum_cls, extra_doc_tokens):
    ours = {m.value for m in enum_cls}
    doc = _doc_values(enum_cls.__name__) - extra_doc_tokens
    assert ours == doc


def test_artifact_type_values_are_documented():
    row = next(line for line in CONVENTIONS.splitlines() if line.startswith("| `ArtifactType` |"))
    for m in enums.ArtifactType:
        assert f"`{m.value}`" in row


def test_warning_codes_match_conventions():
    section = CONVENTIONS.split("### 3.6a")[1].split("###")[0]
    documented = set(re.findall(r"`([A-Z_]+)`", section))
    assert {w.value for w in WarningCode} == documented


def test_error_codes_are_documented():
    section = CONVENTIONS.split("### 3.7")[1].split("## 4.")[0]
    for code in enums.ErrorCode:
        assert f"`{code.value}`" in section, code


def test_warning_texts_match_ui_spec():
    section = UI_SPEC.split("## 6.")[1].split("## 7.")[0]
    rows = {}
    for line in section.splitlines():
        m = re.match(r"\| (`[A-Z_]+`(?: / `[A-Z_]+`)*) \| (.+) \|$", line)
        if m:
            for code in re.findall(r"`([A-Z_]+)`", m.group(1)):
                rows[code] = m.group(2).strip()
    for code, text in WARNING_TEXTS.items():
        assert rows[code.value] == text, code


def test_every_availability_reason_has_a_sentence():
    assert set(AVAILABILITY_REASON_TEXTS) == set(enums.AvailabilityReason)
    assert all(t.endswith(".") for t in AVAILABILITY_REASON_TEXTS.values())


def test_warning_helper_fills_placeholders_and_defaults():
    w = warning(WarningCode.AMENDMENT_EVIDENCE, form="10-K/A")
    assert w.message == "Part of this answer relies on an amended filing (10-K/A)."
    assert "not stated" in warning(WarningCode.OVERDUE_FILING).message


def test_limits_and_disclaimer_match_spec():
    assert SELECTION_MAX_ISSUERS == 5 and INDUSTRY_SCOPE_MAX_ISSUERS == 12 and QUESTION_MAX_CHARS == 2000
    assert DISCLAIMER == "Factual analysis of SEC filings. Not investment advice."
    assert DISCLAIMER in UI_SPEC
    assert [industry_final_k(n) for n in (1, 4, 5, 12, 20)] == [8, 8, 10, 24, 24]
    assert CONTRACT_VERSION == "2.0.0"


def test_deterministic_identifiers():
    assert UUID("6f1c1a52-3c0e-5b7e-9a51-0c11c2e0a000") == NS_CII
    assert issuer_id_for("0000029915") == uuid5(NS_CII, "issuer:0000029915")
    assert filing_id_for("0001193125-15-118890") == uuid5(NS_CII, "filing:0001193125-15-118890")
    with pytest.raises(ValueError):
        issuer_id_for("29915")


def _citation(**kw):
    ref = IssuerRef(issuer_id=issuer_id_for("0099000101"), cik="0099000101", name="X")
    base = dict(
        citation_no=1,
        evidence_label="E1",
        kind=EvidenceKind.CHUNK,
        issuer=ref,
        accession_number="0099000101-26-000001",
        form="10-K",
        filing_date=date(2026, 2, 1),
        report_period_end=None,
        section_code=None,
        section_title=None,
        sec_document_url=None,
        sec_filing_index_url=None,
        anchor_id=None,
        page_hint=None,
        chunk_id=None,
        fact_id=None,
        calc_id=None,
        validation=CitationValidation(status=CitationValidationStatus.VALID, checks={}, errors=[]),
    )
    base.update(kw)
    return Citation(**base)


def test_citation_validators():
    assert _citation().form == "10-K"
    with pytest.raises(ValidationError):
        _citation(accession_number=None)
    with pytest.raises(ValidationError):
        _citation(kind=EvidenceKind.CATALOGUE)  # catalogue needs catalogue_checked_at
    with pytest.raises(ValidationError):
        _citation(sec_document_url="https://evil.example.com/x")
    with pytest.raises(ValidationError):
        _citation(quote_excerpt="x" * 301)


def test_calc_input_requires_exactly_one_binding():
    with pytest.raises(ValidationError):
        CalcInput(
            role="r",
            concept_group=None,
            fact=None,
            input_metric_id=None,
            candidates_considered=0,
            selection_reason="x",
            sec_filing_url=None,
        )
    with pytest.raises(ValidationError):
        CalcInput(
            role="r",
            concept_group="revenue",
            fact=None,
            input_metric_id="m",
            candidates_considered=0,
            selection_reason="x",
            sec_filing_url=None,
        )
