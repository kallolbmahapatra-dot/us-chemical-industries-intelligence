"""Citation and draft-answer contracts (F §4.7, F §2.8; I §3; H §8).

The model never writes URLs: ``CitationBuilder`` builds citations from registry data, and
``CitationValidator`` validates and numbers them. ``DraftSentence`` and ``CandidateCitation`` are
referenced by I §3 / F §2.8 without a definition; they carry the minimum fields H §8.1 implies.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from cii.contracts.base import ContractModel
from cii.contracts.enums import CitationValidationStatus, ErrorCode, EvidenceKind, PromptStrategy
from cii.contracts.ids import Accession, ArchiveUrl, EvidenceLabel
from cii.contracts.issuer import IssuerRef

_FILING_KINDS = (EvidenceKind.chunk, EvidenceKind.fact, EvidenceKind.calculation)


class SentenceSupport(ContractModel):
    """V8 content-word overlap between one citing sentence and the best-matching sentence of the
    cited filing text (H §8.2). Only filing-text citations carry it."""

    sentence_index: int = Field(ge=0)
    score: float = Field(ge=0.0, le=1.0)


class CitationValidation(ContractModel):
    status: CitationValidationStatus
    checks: dict[str, bool]
    errors: list[ErrorCode]
    # 2026-12-02: the V8 score per citing sentence, so that the critic can tell a weakly worded
    # paraphrase from a claim the passage does not make at all (the status stays as H §8.2 defines it).
    support: list[SentenceSupport] = Field(default_factory=list)


def _kind_rule_violation(
    *,
    kind: EvidenceKind,
    accession_number: str | None,
    form: str | None,
    filing_date: date | None,
    sec_document_url: str | None,
    sec_filing_index_url: str | None,
    catalogue_checked_at: object | None,
    quote_excerpt: str | None,
) -> str | None:
    """The F §4.7 kind rules that hold for candidate and validated citations alike.

    Chunk, fact and calculation citations name their filing (for a calculation: the basis
    filing); a chunk citation always has both SEC URLs, because documents are only fetched from
    a verified archive path; a catalogue citation carries no SEC URL and cites the availability
    check time; a quote is verbatim chunk text, so only chunk citations have one.
    """
    if kind in _FILING_KINDS and (accession_number is None or form is None or filing_date is None):
        return "chunk, fact and calculation citations need accession_number, form and filing_date"
    if kind is EvidenceKind.chunk and (sec_document_url is None or sec_filing_index_url is None):
        return "a chunk citation has both SEC URLs"
    if kind is EvidenceKind.catalogue:
        if catalogue_checked_at is None:
            return "a catalogue citation needs catalogue_checked_at"
        if sec_document_url is not None or sec_filing_index_url is not None:
            return "a catalogue citation carries no SEC URL"
    if quote_excerpt is not None and kind is not EvidenceKind.chunk:
        return "quote_excerpt is only allowed for chunk citations"
    return None


class Citation(ContractModel):
    """A validated, numbered citation (F §4.7), built from registry data, never from model text."""

    citation_no: int = Field(ge=1)
    evidence_label: EvidenceLabel
    kind: EvidenceKind
    issuer: IssuerRef
    # required unless kind == catalogue
    accession_number: Accession | None
    form: str | None
    filing_date: date | None
    report_period_end: date | None
    section_code: str | None
    section_title: str | None
    # chunk: always set; fact/calculation: set when the filing's archive CIK is verified
    sec_document_url: ArchiveUrl | None
    sec_filing_index_url: ArchiveUrl | None
    anchor_id: str | None
    page_hint: str | None
    # verbatim from chunk text (kind == chunk only)
    quote_excerpt: str | None = Field(None, max_length=300)
    chunk_id: UUID | None
    fact_id: UUID | None
    calc_id: UUID | None
    # kind == catalogue: the availability run time cited
    catalogue_checked_at: AwareDatetime | None = None
    # co-registrants named with the citation
    joint_filers: list[IssuerRef] = Field(default_factory=list)
    validation: CitationValidation

    @model_validator(mode="after")
    def _kind_rules(self) -> Citation:
        violation = _kind_rule_violation(
            kind=self.kind,
            accession_number=self.accession_number,
            form=self.form,
            filing_date=self.filing_date,
            sec_document_url=self.sec_document_url,
            sec_filing_index_url=self.sec_filing_index_url,
            catalogue_checked_at=self.catalogue_checked_at,
            quote_excerpt=self.quote_excerpt,
        )
        if violation:
            raise ValueError(violation)
        # H §8.2 V4a: a fact/calculation citation of a filing whose archive CIK is not verified
        # carries no URL and the warning code CITATION_URL_UNVERIFIED.
        if self.kind in (EvidenceKind.fact, EvidenceKind.calculation):
            flagged = ErrorCode.CITATION_URL_UNVERIFIED in self.validation.errors
            has_url = self.sec_document_url is not None or self.sec_filing_index_url is not None
            if flagged and has_url:
                raise ValueError("a citation flagged CITATION_URL_UNVERIFIED carries no SEC URL")
            if not flagged and self.sec_filing_index_url is None:
                raise ValueError(
                    "a fact or calculation citation without a filing index URL must carry "
                    "CITATION_URL_UNVERIFIED"
                )
        return self


class CandidateCitation(ContractModel):
    """A citation built by ``CitationBuilder``, before validation and numbering.

    Not defined in F: the registry-derived fields of ``Citation`` (everything except
    ``citation_no`` and ``validation``) plus ``sentence_indexes``, the ``DraftSentence.index``
    values that cite ``evidence_label``.
    """

    evidence_label: EvidenceLabel
    kind: EvidenceKind
    issuer: IssuerRef
    accession_number: Accession | None
    form: str | None
    filing_date: date | None
    report_period_end: date | None
    section_code: str | None
    section_title: str | None
    sec_document_url: ArchiveUrl | None
    sec_filing_index_url: ArchiveUrl | None
    anchor_id: str | None
    page_hint: str | None
    quote_excerpt: str | None = Field(None, max_length=300)
    chunk_id: UUID | None
    fact_id: UUID | None
    calc_id: UUID | None
    catalogue_checked_at: AwareDatetime | None = None
    joint_filers: list[IssuerRef] = Field(default_factory=list)
    sentence_indexes: list[int] = Field(min_length=1)

    @model_validator(mode="after")
    def _kind_rules(self) -> CandidateCitation:
        violation = _kind_rule_violation(
            kind=self.kind,
            accession_number=self.accession_number,
            form=self.form,
            filing_date=self.filing_date,
            sec_document_url=self.sec_document_url,
            sec_filing_index_url=self.sec_filing_index_url,
            catalogue_checked_at=self.catalogue_checked_at,
            quote_excerpt=self.quote_excerpt,
        )
        if violation:
            raise ValueError(violation)
        return self


class CitationReport(ContractModel):
    citations: list[Citation]
    invalid_labels: list[str]
    uncited_sentences: list[int]
    unsupported_numbers: list[str]
    violations: list[ErrorCode]


class DraftSentence(ContractModel):
    """One sentence of a draft with the evidence labels written after it (H §8.1 step 2).

    Not defined in I §3. ``labels`` are the labels as the model wrote them: an unknown or
    malformed label must be representable so that the validator can report it.
    """

    index: int = Field(ge=0)
    text: str
    labels: list[str] = Field(default_factory=list)


class DraftAnswer(ContractModel):
    """I §3. Markdown with ``[E#]`` labels (P2 JSON is rendered into this form)."""

    strategy: PromptStrategy
    text: str
    sentences: list[DraftSentence]  # split + labels, filled by CitationBuilder
    limitations: list[str]


__all__ = [
    "CandidateCitation",
    "Citation",
    "CitationReport",
    "CitationValidation",
    "DraftAnswer",
    "DraftSentence",
    "SentenceSupport",
]
