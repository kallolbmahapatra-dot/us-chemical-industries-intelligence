"""Citation construction and validation (H §8; F §2.8, §4.7; I §3).

``CitationBuilderImpl`` (H §8.1)
    Splits the draft into sentences and extracts the ``[E#]`` labels written after each one,
    maps labels to evidence items and builds every citation field FROM REGISTRY / EVIDENCE DATA:
    filing identity from the retrieved chunk's ``FilingRef`` (or the registry for facts and
    calculations), the chunk's own document URL from the validated payload (``ChunkUrlIndex``;
    for a non-exhibit chunk without one, the filing's primary document URL), ``#anchor`` when an
    anchor exists, and the filing index URL. The model never writes URLs, accessions or
    citations. The quote is the chunk sentence with the highest overlap with the citing answer
    sentence, verbatim, at most 300 characters.

``CitationValidatorImpl`` (H §8.2, exactly V1-V8)
    V1 label exists in the evidence set (and the citation matches its evidence item)
    V2 evidence issuer is in the run scope
    V3 accession, form, filing date and section equal the registry rows
    V4 every SEC URL lies under ``https://www.sec.gov/Archives/edgar/data/{int(archive_cik)}/
       {accession_nodash}/`` for the filing's VERIFIED archive CIK, which must be one of the
       filing's header filers; the index URL equals the registry's; V4a: a fact/calculation
       citation without a verified filing carries no URL and the warning CITATION_URL_UNVERIFIED
    V5 ``sha256(evidence text) == document_chunk.text_sha256``
    V6 every number of a cited sentence appears in the cited text after normalization, or equals
       a cited fact / calculation input or output (including calculation display values) within
       display rounding; years and identifiers are excluded
    V7 every factual sentence (a number, an issuer name or a disclosure verb) has >= 1 valid label
    V8 content-word Jaccard >= 0.15 between the sentence and the best-matching sentence of the
       cited chunk text, else ``weak_support`` (a warning). Comparing against the whole chunk
       would make every citation weak (a sentence is a small fraction of a chunk), so the
       best-matching sentence — the quote basis of H §8.1 step 3 — is used.

Invalid citations are returned with status ``invalid``; callers must not render their links.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final
from uuid import UUID

from cii.contracts.calc import CalculationResult
from cii.contracts.citations import (
    CandidateCitation,
    Citation,
    CitationReport,
    CitationValidation,
    DraftAnswer,
    DraftSentence,
    SentenceSupport,
)
from cii.contracts.enums import ArchiveCikStatus, CitationValidationStatus, ErrorCode, EvidenceKind
from cii.contracts.errors import CIIError
from cii.contracts.filing import Filing, archive_directory_url
from cii.contracts.ids import sha256_hex
from cii.contracts.issuer import IssuerRef
from cii.contracts.retrieval import EvidenceItem, RetrievedChunk
from cii.contracts.sec_links import is_valid_archive_url
from cii.ingestion.api import ChunkQuery
from cii.registry.api import FilingRegistry
from cii.retrieval.ports import ChunkUrlIndex, IssuerDirectory
from cii.retrieval.text import (
    NumberToken,
    content_terms,
    extract_numbers,
    is_valid_label,
    jaccard,
    rounds_to,
    sentence_spans,
    split_draft,
)

QUOTE_MAX_CHARS: Final = 300
WEAK_SUPPORT_MIN: Final = 0.15
_FRAGMENT = re.compile(r"[A-Za-z0-9_\-.:]{1,100}")
_LABEL_IN_TEXT = re.compile(r"\[[Ee][^\[\]\n]{0,40}\]")
_SCALES: Final = (Decimal(1), Decimal(10) ** 3, Decimal(10) ** 6, Decimal(10) ** 9)
_DISCLOSURE_TEXT: Final = """
    reported reports disclosed discloses stated states announced announces recorded records
    recognized recognised expects expected anticipates anticipated estimated estimates noted
    filed increased decreased rose fell declined grew totaled totalled amounted acquired divested
    agreed completed paid issued repurchased generated incurred"""
DISCLOSURE_VERBS: Final = frozenset(_DISCLOSURE_TEXT.split())
_GENERIC_TEXT: Final = """
    the chemical chemicals company corp corporation inc incorporated international group
    holdings industries limited ltd plc llc"""
_GENERIC_NAME_WORDS: Final = frozenset(_GENERIC_TEXT.split())
_INVALID_CODES: Final = frozenset(
    {
        ErrorCode.CITATION_LABEL_UNKNOWN,
        ErrorCode.CITATION_OUT_OF_SCOPE,
        ErrorCode.CITATION_REGISTRY_MISMATCH,
        ErrorCode.CITATION_URL_INVALID,
        ErrorCode.CITATION_TEXT_HASH_MISMATCH,
        ErrorCode.CITATION_UNSUPPORTED_NUMBER,
        ErrorCode.CITATION_MISSING,
    }
)


def draft_sentences(draft: DraftAnswer) -> list[DraftSentence]:
    """The draft's sentences: as given, or split from ``draft.text`` (H §8.1 step 2)."""
    if draft.sentences:
        return list(draft.sentences)
    return [
        DraftSentence(index=index, text=sentence.text, labels=list(sentence.labels))
        for index, sentence in enumerate(split_draft(draft.text))
    ]


def prepare_draft(draft: DraftAnswer) -> DraftAnswer:
    """A copy of ``draft`` with ``sentences`` filled (the builder's split)."""
    return draft.model_copy(update={"sentences": draft_sentences(draft)})


def best_sentence(text: str, answers: Iterable[str]) -> tuple[str | None, float]:
    """The sentence of ``text`` that best matches any answer sentence, and its Jaccard."""
    answer_list = list(answers)
    best: str | None = None
    best_key: tuple[int, float, int] | None = None
    best_jaccard = 0.0
    for position, sentence in enumerate(sentence_spans(text)):
        terms = content_terms(sentence)
        for answer in answer_list:
            score = jaccard(sentence, answer)
            key = (len(terms & content_terms(answer)), score, -position)
            if best_key is None or key > best_key:
                best, best_key, best_jaccard = sentence, key, score
    return best, best_jaccard


def _label_number(label: str) -> int:
    return int(label[1:]) if is_valid_label(label) else 10**6


def _strip_labels(text: str) -> str:
    return _LABEL_IN_TEXT.sub(" ", text)


@dataclass
class _Names:
    filings: FilingRegistry
    directory: IssuerDirectory | None

    def filing(self, ref: UUID | str | None) -> Filing | None:
        if ref is None:
            return None
        try:
            return self.filings.get_filing(ref)
        except CIIError:
            return None

    def ref(self, issuer_id: UUID, cik: str, filing: Filing | None) -> IssuerRef:
        if filing is not None:
            for filer in filing.header_filers:
                if filer.cik == cik:
                    return IssuerRef(issuer_id=issuer_id, cik=cik, name=filer.conformed_name)
        if self.directory is not None:
            found = self.directory.refs([issuer_id]).get(issuer_id)
            if found is not None and found.cik == cik:
                return found
        return IssuerRef(issuer_id=issuer_id, cik=cik, name=f"CIK {cik}")


class CitationBuilderImpl:
    """``CitationBuilder``: candidate citations from evidence and registry data only."""

    def __init__(
        self,
        *,
        filings: FilingRegistry,
        url_index: ChunkUrlIndex | None = None,
        directory: IssuerDirectory | None = None,
    ) -> None:
        self._names = _Names(filings, directory)
        self._url_index = url_index

    def build(self, draft: DraftAnswer, evidence: list[EvidenceItem]) -> list[CandidateCitation]:
        sentences = draft_sentences(draft)
        by_label = {item.label: item for item in evidence}
        uses: dict[str, list[int]] = {}
        texts: dict[int, str] = {sentence.index: sentence.text for sentence in sentences}
        for sentence in sentences:
            for label in sentence.labels:
                if is_valid_label(label) and label in by_label:
                    indexes = uses.setdefault(label, [])
                    if sentence.index not in indexes:
                        indexes.append(sentence.index)
        candidates: list[CandidateCitation] = []
        for label, indexes in uses.items():
            candidate = self._candidate(by_label[label], indexes, [texts[i] for i in indexes])
            if candidate is not None:
                candidates.append(candidate)
        return candidates

    def _candidate(
        self, item: EvidenceItem, indexes: list[int], answers: list[str]
    ) -> CandidateCitation | None:
        if item.chunk is not None:
            return self._chunk_candidate(item.label, item.chunk, indexes, answers)
        if item.fact is not None:
            fact = item.fact
            filing = self._names.filing(fact.filing_id or fact.accession_number)
            verified = (
                filing is not None
                and filing.archive_cik_status is ArchiveCikStatus.verified
                and filing.sec_filing_index_url is not None
            )
            return CandidateCitation(
                evidence_label=item.label,
                kind=EvidenceKind.fact,
                issuer=self._names.ref(fact.issuer_id, fact.cik, filing),
                accession_number=fact.accession_number,
                form=fact.form,
                filing_date=fact.filed_date,
                report_period_end=fact.period_end,
                section_code=None,
                section_title=None,
                sec_document_url=filing.sec_primary_document_url if verified and filing else None,
                sec_filing_index_url=filing.sec_filing_index_url if verified and filing else None,
                anchor_id=None,
                page_hint=None,
                chunk_id=None,
                fact_id=fact.fact_id,
                calc_id=None,
                sentence_indexes=indexes,
            )
        if item.calculation is not None:
            return self._calc_candidate(item.label, item.calculation, indexes)
        entry = item.catalogue
        if entry is None or entry.last_success_at is None:
            return None  # a catalogue citation cites the availability check time (F §4.7)
        return CandidateCitation(
            evidence_label=item.label,
            kind=EvidenceKind.catalogue,
            issuer=entry.issuer,
            accession_number=None,
            form=None,
            filing_date=None,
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
            catalogue_checked_at=entry.last_success_at,
            sentence_indexes=indexes,
        )

    def _chunk_candidate(
        self, label: str, chunk: RetrievedChunk, indexes: list[int], answers: list[str]
    ) -> CandidateCitation | None:
        document = self._url_index.get(chunk.chunk_id) if self._url_index is not None else None
        if document is None and not chunk.section_code.upper().startswith("EX"):
            document = chunk.filing.sec_primary_document_url
        index_url = chunk.filing.sec_filing_index_url
        if document is None or index_url is None:
            return None
        anchor = chunk.locator.anchor_id
        if anchor and "#" not in document and _FRAGMENT.fullmatch(anchor):
            document = f"{document}#{anchor}"
        quote, _ = best_sentence(chunk.text, answers)
        return CandidateCitation(
            evidence_label=label,
            kind=EvidenceKind.chunk,
            issuer=chunk.issuer,
            accession_number=chunk.filing.accession_number,
            form=chunk.filing.form,
            filing_date=chunk.filing.filing_date,
            report_period_end=chunk.report_period_end,
            section_code=chunk.section_code,
            section_title=chunk.section_title,
            sec_document_url=document,
            sec_filing_index_url=index_url,
            anchor_id=anchor,
            page_hint=chunk.locator.page_hint,
            quote_excerpt=quote[:QUOTE_MAX_CHARS] if quote else None,
            chunk_id=chunk.chunk_id,
            fact_id=None,
            calc_id=None,
            joint_filers=list(chunk.co_issuers),
            sentence_indexes=indexes,
        )

    def _calc_candidate(
        self, label: str, calc: CalculationResult, indexes: list[int]
    ) -> CandidateCitation | None:
        if not calc.citations:
            return None
        basis = calc.citations[0]  # F §4.7: calculation filing fields describe the basis filing
        filing = self._names.filing(basis.filing_id)
        cik = next(
            (
                link.cik
                for link in (filing.linked_issuers if filing else [])
                if link.issuer_id == calc.issuer_id
            ),
            None,
        ) or next(
            (
                entry.fact.cik
                for entry in calc.trace.inputs
                if entry.fact is not None and entry.fact.issuer_id == calc.issuer_id
            ),
            None,
        )
        if cik is None:
            return None
        verified = basis.archive_cik is not None and basis.sec_filing_index_url is not None
        return CandidateCitation(
            evidence_label=label,
            kind=EvidenceKind.calculation,
            issuer=self._names.ref(calc.issuer_id, cik, filing),
            accession_number=basis.accession_number,
            form=basis.form,
            filing_date=basis.filing_date,
            report_period_end=basis.report_date,
            section_code=None,
            section_title=None,
            sec_document_url=basis.sec_primary_document_url if verified else None,
            sec_filing_index_url=basis.sec_filing_index_url if verified else None,
            anchor_id=None,
            page_hint=None,
            chunk_id=None,
            fact_id=None,
            calc_id=calc.calc_id,
            joint_filers=list(basis.joint_filers),
            sentence_indexes=indexes,
        )


# --- validation ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Evidence:
    amounts: frozenset[Decimal]
    percents: frozenset[Decimal]


def _expand(value: Decimal, scaled: bool) -> set[Decimal]:
    absolute = abs(value)
    return {absolute * scale for scale in _SCALES} if scaled else {absolute}


def _token_evidence(tokens: Iterable[NumberToken]) -> tuple[set[Decimal], set[Decimal]]:
    amounts: set[Decimal] = set()
    percents: set[Decimal] = set()
    for token in tokens:
        percents.add(token.value)  # tables often omit the % sign
        if token.percent:
            continue
        amounts |= _expand(token.absolute, token.multiplier == 1)
    return amounts, percents


def _calc_evidence(calc: CalculationResult) -> tuple[set[Decimal], set[Decimal]]:
    amounts: set[Decimal] = set()
    percents: set[Decimal] = set()
    # Outputs (value, raw value, display value) and the selected input facts (H §8.2 V6:
    # "a cited calculation's input/output"); never intermediate steps or reason codes.
    values = [calc.value, calc.trace.raw_value]
    values += [entry.fact.value_numeric for entry in calc.trace.inputs if entry.fact is not None]
    for value in values:
        if value is None:
            continue
        amounts |= _expand(value, False)
        if abs(value) <= 10:
            percents.add(abs(value) * 100)  # ratios displayed as percent
    if calc.trace.display_value:
        display_amounts, display_percents = _token_evidence(
            extract_numbers(calc.trace.display_value, exclude_identifiers=False)
        )
        amounts |= display_amounts
        percents |= display_percents
    return amounts, percents


def _supported(token: NumberToken, evidence: Sequence[_Evidence]) -> bool:
    for item in evidence:
        if token.percent:
            if any(rounds_to(value, token) for value in item.percents):
                return True
        elif any(rounds_to(value, token) for value in item.amounts):
            return True
    return False


def _name_patterns(names: Iterable[str]) -> list[re.Pattern[str]]:
    patterns: list[re.Pattern[str]] = []
    for name in {name for name in names if name and not name.startswith("CIK ")}:
        patterns.append(re.compile(re.escape(name), re.IGNORECASE))
        distinctive = next(
            (
                word
                for word in re.findall(r"[A-Za-z][A-Za-z&'-]+", name)
                if len(word) >= 4 and word.lower() not in _GENERIC_NAME_WORDS
            ),
            None,
        )
        if distinctive:
            patterns.append(re.compile(rf"\b{re.escape(distinctive)}\b", re.IGNORECASE))
    return patterns


class CitationValidatorImpl:
    """``CitationValidator``: H §8.2 V1-V8 against the registry and the evidence set."""

    def __init__(
        self,
        *,
        filings: FilingRegistry,
        chunks: ChunkQuery,
        weak_support_min: float = WEAK_SUPPORT_MIN,
    ) -> None:
        self._filings = filings
        self._chunks = chunks
        self._weak_support_min = weak_support_min

    def _filing(self, accession: str | None, cache: dict[str, Filing | None]) -> Filing | None:
        if accession is None:
            return None
        if accession not in cache:
            try:
                cache[accession] = self._filings.get_filing(accession)
            except CIIError:
                cache[accession] = None
        return cache[accession]

    @staticmethod
    def _matches_evidence(candidate: CandidateCitation, item: EvidenceItem) -> bool:
        if item.kind is not candidate.kind:
            return False
        if item.chunk is not None:
            chunk = item.chunk
            return (
                candidate.chunk_id == chunk.chunk_id
                and candidate.issuer == chunk.issuer
                and candidate.accession_number == chunk.filing.accession_number
                and candidate.form == chunk.filing.form
                and candidate.filing_date == chunk.filing.filing_date
                and candidate.section_code == chunk.section_code
                and (candidate.quote_excerpt is None or candidate.quote_excerpt in chunk.text)
            )
        if item.fact is not None:
            fact = item.fact
            return (
                candidate.fact_id == fact.fact_id
                and candidate.issuer.issuer_id == fact.issuer_id
                and candidate.accession_number == fact.accession_number
                and candidate.form == fact.form
                and candidate.filing_date == fact.filed_date
            )
        if item.calculation is not None:
            calc = item.calculation
            basis = calc.citations[0] if calc.citations else None
            return (
                candidate.calc_id == calc.calc_id
                and candidate.issuer.issuer_id == calc.issuer_id
                and basis is not None
                and candidate.accession_number == basis.accession_number
            )
        assert item.catalogue is not None
        return candidate.issuer == item.catalogue.issuer

    def _registry_ok(self, candidate: CandidateCitation, cache: dict[str, Filing | None]) -> bool:
        if candidate.kind is EvidenceKind.catalogue:
            return True
        filing = self._filing(candidate.accession_number, cache)
        if (
            filing is None
            or filing.form != candidate.form
            or filing.filing_date != candidate.filing_date
        ):
            return False
        if candidate.kind is EvidenceKind.chunk:
            rows = self._chunks.get_chunks([candidate.chunk_id]) if candidate.chunk_id else []
            return (
                len(rows) == 1
                and rows[0].filing_id == filing.filing_id
                and rows[0].locator.section_code == candidate.section_code
            )
        return True

    def _urls_ok(self, candidate: CandidateCitation, cache: dict[str, Filing | None]) -> bool:
        urls = [u for u in (candidate.sec_document_url, candidate.sec_filing_index_url) if u]
        if not urls:
            return candidate.kind is not EvidenceKind.chunk
        filing = self._filing(candidate.accession_number, cache)
        if (
            filing is None
            or filing.archive_cik_status is not ArchiveCikStatus.verified
            or filing.archive_cik is None
            or filing.archive_cik not in {filer.cik for filer in filing.header_filers}
        ):
            return False
        prefix = archive_directory_url(filing.archive_cik, filing.accession_number)
        return (
            all(url.startswith(prefix) for url in urls)
            and all(
                is_valid_archive_url(url, accession=filing.accession_number, cik=filing.archive_cik)
                for url in urls
            )
            and (
                candidate.sec_filing_index_url is None
                or candidate.sec_filing_index_url == filing.sec_filing_index_url
            )
        )

    def _hash_ok(self, candidate: CandidateCitation, item: EvidenceItem | None) -> bool:
        if candidate.kind is not EvidenceKind.chunk:
            return True
        if item is None or item.chunk is None:
            return False
        chunk = item.chunk
        rows = self._chunks.get_chunks([chunk.chunk_id])
        return (
            sha256_hex(chunk.text) == chunk.text_sha256
            and len(rows) == 1
            and rows[0].text_sha256 == chunk.text_sha256
        )

    @staticmethod
    def _evidence_numbers(
        item: EvidenceItem, calculations: dict[UUID, CalculationResult]
    ) -> _Evidence:
        amounts: set[Decimal] = set()
        percents: set[Decimal] = set()
        if item.chunk is not None:
            amounts, percents = _token_evidence(
                extract_numbers(item.chunk.text, exclude_identifiers=False)
            )
        elif item.fact is not None:
            amounts = _expand(item.fact.value_numeric, False)
            if abs(item.fact.value_numeric) <= 10:
                percents = {abs(item.fact.value_numeric) * 100}
        elif item.calculation is not None:
            calc = calculations.get(item.calculation.calc_id, item.calculation)
            amounts, percents = _calc_evidence(calc)
        return _Evidence(frozenset(amounts), frozenset(percents))

    def _support(
        self, candidate: CandidateCitation, item: EvidenceItem | None, texts: dict[int, str]
    ) -> list[SentenceSupport]:
        """V8 score of each sentence citing a filing-text candidate (none for other kinds)."""
        if candidate.kind is not EvidenceKind.chunk or item is None or item.chunk is None:
            return []
        out: list[SentenceSupport] = []
        for index in candidate.sentence_indexes:
            _, score = best_sentence(item.chunk.text, [texts.get(index, "")])
            out.append(SentenceSupport(sentence_index=index, score=round(max(0.0, min(1.0, score)), 4)))
        return out

    def validate(
        self,
        draft: DraftAnswer,
        candidates: list[CandidateCitation],
        evidence: list[EvidenceItem],
        calculations: list[CalculationResult],
        scope_issuer_ids: list[UUID],
    ) -> CitationReport:
        sentences = draft_sentences(draft)
        texts = {sentence.index: _strip_labels(sentence.text) for sentence in sentences}
        labels_of = {sentence.index: set(sentence.labels) for sentence in sentences}
        by_label = {item.label: item for item in evidence}
        calc_by_id = {calc.calc_id: calc for calc in calculations}
        scope = set(scope_issuer_ids)
        cache: dict[str, Filing | None] = {}

        invalid_labels: list[str] = []
        for sentence in sentences:
            for label in sentence.labels:
                if (
                    not is_valid_label(label) or label not in by_label
                ) and label not in invalid_labels:
                    invalid_labels.append(label)

        ordered = sorted(
            candidates,
            key=lambda c: (min(c.sentence_indexes), _label_number(c.evidence_label)),
        )
        checks: list[dict[str, bool]] = []
        errors: list[list[ErrorCode]] = []
        for candidate in ordered:
            item = by_label.get(candidate.evidence_label)
            v1 = (
                is_valid_label(candidate.evidence_label)
                and item is not None
                and self._matches_evidence(candidate, item)
                and all(
                    candidate.evidence_label in labels_of.get(index, set())
                    for index in candidate.sentence_indexes
                )
            )
            check = {
                "V1": v1,
                "V2": candidate.issuer.issuer_id in scope,
                "V3": self._registry_ok(candidate, cache),
                "V4": self._urls_ok(candidate, cache),
                "V5": self._hash_ok(candidate, item),
            }
            found: list[ErrorCode] = []
            for rule, code in (
                ("V1", ErrorCode.CITATION_LABEL_UNKNOWN),
                ("V2", ErrorCode.CITATION_OUT_OF_SCOPE),
                ("V3", ErrorCode.CITATION_REGISTRY_MISMATCH),
                ("V4", ErrorCode.CITATION_URL_INVALID),
                ("V5", ErrorCode.CITATION_TEXT_HASH_MISMATCH),
            ):
                if not check[rule]:
                    found.append(code)
            if candidate.kind in (EvidenceKind.fact, EvidenceKind.calculation) and (
                candidate.sec_filing_index_url is None
            ):
                found.append(ErrorCode.CITATION_URL_UNVERIFIED)  # V4a: warning only
            checks.append(check)
            errors.append(found)

        # V6 per cited sentence, over the evidence of the citations that passed V1-V5.
        unsupported: list[str] = []
        failed_sentences: set[int] = set()
        for sentence in sentences:
            citing = [
                position
                for position, candidate in enumerate(ordered)
                if sentence.index in candidate.sentence_indexes and all(checks[position].values())
            ]
            if not citing:
                continue
            evidence_numbers = [
                self._evidence_numbers(by_label[ordered[position].evidence_label], calc_by_id)
                for position in citing
            ]
            for token in extract_numbers(texts[sentence.index]):
                if not _supported(token, evidence_numbers):
                    unsupported.append(token.raw)
                    failed_sentences.add(sentence.index)

        citations: list[Citation] = []
        statuses: dict[str, CitationValidationStatus] = {}
        for number, (candidate, check, found) in enumerate(
            zip(ordered, checks, errors, strict=True), 1
        ):
            item = by_label.get(candidate.evidence_label)
            check["V6"] = not failed_sentences.intersection(candidate.sentence_indexes)
            if not check["V6"]:
                found.append(ErrorCode.CITATION_UNSUPPORTED_NUMBER)
            support = self._support(candidate, item, texts)
            weak = any(entry.score < self._weak_support_min for entry in support)
            check["V8"] = not weak
            if any(code in _INVALID_CODES for code in found):
                status = CitationValidationStatus.invalid
            elif weak:
                status = CitationValidationStatus.weak_support
            else:
                status = CitationValidationStatus.valid
            statuses[candidate.evidence_label] = status
            fields = candidate.model_dump(exclude={"sentence_indexes"})
            if ErrorCode.CITATION_URL_UNVERIFIED in found:
                fields["sec_document_url"] = None  # a citation flagged unverified carries no URL
                fields["sec_filing_index_url"] = None
            citations.append(
                Citation(
                    citation_no=number,
                    validation=CitationValidation(status=status, checks=check, errors=found, support=support),
                    **fields,
                )
            )

        # V7: factual sentences need at least one valid (or weakly supported) label.
        names = [item.chunk.issuer.name for item in evidence if item.chunk is not None]
        names += [co.name for item in evidence if item.chunk for co in item.chunk.co_issuers]
        names += [item.catalogue.issuer.name for item in evidence if item.catalogue is not None]
        names += [candidate.issuer.name for candidate in ordered]
        patterns = _name_patterns(names)
        uncited: list[int] = []
        for sentence in sentences:
            text = texts[sentence.index]
            words = {word.lower() for word in re.findall(r"[A-Za-z]+", text)}
            factual = (
                bool(extract_numbers(text))
                or any(pattern.search(text) for pattern in patterns)
                or bool(words & DISCLOSURE_VERBS)
            )
            supported = any(
                statuses.get(label)
                in (
                    CitationValidationStatus.valid,
                    CitationValidationStatus.weak_support,
                )
                for label in sentence.labels
            )
            if factual and not supported:
                uncited.append(sentence.index)

        violations: set[ErrorCode] = {
            code for found in errors for code in found if code in _INVALID_CODES
        }
        if invalid_labels:
            violations.add(ErrorCode.CITATION_LABEL_UNKNOWN)
        if uncited:
            violations.add(ErrorCode.CITATION_MISSING)
        return CitationReport(
            citations=citations,
            invalid_labels=invalid_labels,
            uncited_sentences=uncited,
            unsupported_numbers=unsupported,
            violations=[code for code in ErrorCode if code in violations],
        )


__all__ = [
    "DISCLOSURE_VERBS",
    "QUOTE_MAX_CHARS",
    "WEAK_SUPPORT_MIN",
    "CitationBuilderImpl",
    "CitationValidatorImpl",
    "best_sentence",
    "draft_sentences",
    "prepare_draft",
]
