"""Quality gates of the validate stage (G §7.3).

| Gate | Rule | Effect here |
|---|---|---|
| Decodable | decoding succeeded | enforced earlier: ``PARSE_DECODE_FAILED`` fails the parse stage |
| Non-empty | primary normalized text >= ``min_chars`` (1,000) | ``PARSE_EMPTY_DOCUMENT``: validate fails (not counted); a short exhibit is a warning |
| Section coverage | 10-K items >= 60 %, 10-Q >= 50 % of the characters | warning ``PARSE_SECTION_LOW_CONFIDENCE`` |
| Order | recognized item order monotonic | the sectioner already demoted confidence to ``low``; warning |
| Required sections | 10-K Items 1, 1A, 7; 10-Q Part I Items 1, 2 | warning when missing; ``PARSE_INCORPORATED_BY_REFERENCE`` warning when flagged (EX-13 is fetched by the parse stage) |
| Chunk sanity | no empty chunk, offsets inside the document, estimate <= hard cap when known | hard fail |

No error code exists for a chunk-sanity failure; ``PARSE_UNSUPPORTED_FORMAT`` with
``details.gate = "chunk_sanity"`` is used (reported as a deviation).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from cii.contracts.base import JsonScalar
from cii.contracts.documents import Chunk, DocumentSection
from cii.contracts.enums import ErrorCode, FormFamily
from cii.contracts.errors import CIIError
from cii.contracts.ids import sha256_hex
from cii.ingestion.errors import parse_error
from cii.ingestion.models import ChunkerConfig, DocumentRole, SectioningResult
from cii.ingestion.sectioners.common import FLAG_INCORPORATED_BY_REFERENCE

COVERAGE_PERCENT = {FormFamily.form_10k: 60, FormFamily.form_10q: 50}
REQUIRED_CODES = {
    FormFamily.form_10k: ("10K.ITEM_1", "10K.ITEM_1A", "10K.ITEM_7"),
    FormFamily.form_10q: ("10Q.P1_ITEM_1", "10Q.P1_ITEM_2"),
}
_EMPTY_SHA256 = sha256_hex("")

QualityDocument = tuple[
    DocumentRole, Sequence[DocumentSection], SectioningResult | None, Sequence[Chunk], ChunkerConfig
]


@dataclass(frozen=True, slots=True)
class QualityWarning:
    gate: str
    code: ErrorCode


@dataclass
class QualityReport:
    warnings: list[QualityWarning] = field(default_factory=list)
    failure: CIIError | None = None
    details: dict[str, JsonScalar] = field(default_factory=dict)


def document_chars(sections: Sequence[DocumentSection]) -> int:
    """Length of the normalized text: sections tile the content, so the last one ends it."""
    return max((section.char_end for section in sections), default=0)


def evaluate_quality(
    *,
    form_family: FormFamily,
    documents: Sequence[QualityDocument],
    min_chars: int,
    cap_tokens: Mapping[str, int | None],
) -> QualityReport:
    report = QualityReport()
    seen: set[int] = set()
    total_chunks = 0
    for role, sections, result, chunks, chunker in documents:
        length = document_chars(sections)
        if id(sections) not in seen:
            seen.add(id(sections))
            _document_gates(report, form_family, role, sections, result, length, min_chars)
        total_chunks += len(chunks)
        cap = cap_tokens.get(chunker.chunker_id)
        for chunk in chunks:
            reason: str | None = None
            if (
                chunk.char_start < 0
                or chunk.char_end > length
                or chunk.char_end <= chunk.char_start
            ):
                reason = "offsets"
            elif chunk.text_sha256 == _EMPTY_SHA256 or chunk.token_estimate < 1:
                reason = "empty_chunk"
            elif cap is not None and chunk.token_estimate > cap:
                reason = "over_cap"
            if reason is not None and report.failure is None:
                report.failure = parse_error(
                    ErrorCode.PARSE_UNSUPPORTED_FORMAT,
                    "A chunk failed the sanity gate; the document must be re-chunked.",
                    gate="chunk_sanity",
                    reason=reason,
                    chunker_id=chunker.chunker_id,
                )
    primary = next((d for d in documents if d[0] is DocumentRole.primary), None)
    report.details = {
        "documents": len(seen),
        "chunks": total_chunks,
        "warnings": len(report.warnings),
        "primary_chars": document_chars(primary[1]) if primary else 0,
        "confidence": primary[2].confidence.value if primary and primary[2] else None,
        "coverage": str(primary[2].coverage) if primary and primary[2] else None,
    }
    return report


def _document_gates(
    report: QualityReport,
    form_family: FormFamily,
    role: DocumentRole,
    sections: Sequence[DocumentSection],
    result: SectioningResult | None,
    length: int,
    min_chars: int,
) -> None:
    if length < min_chars:
        if role is DocumentRole.primary:
            if report.failure is None:
                report.failure = parse_error(
                    ErrorCode.PARSE_EMPTY_DOCUMENT,
                    "The primary document has too little text to be counted.",
                    gate="non_empty",
                    chars=length,
                )
        else:
            report.warnings.append(
                QualityWarning("non_empty_exhibit", ErrorCode.PARSE_EMPTY_DOCUMENT)
            )
    if role is not DocumentRole.primary:
        return
    threshold = COVERAGE_PERCENT.get(form_family)
    if threshold is not None:
        covered = sum(s.char_end - s.char_start for s in sections if "ITEM_" in s.section_code)
        if covered * 100 < threshold * max(length, 1):
            report.warnings.append(
                QualityWarning("section_coverage", ErrorCode.PARSE_SECTION_LOW_CONFIDENCE)
            )
    if result is not None and result.order_violation:
        report.warnings.append(QualityWarning("order", ErrorCode.PARSE_SECTION_LOW_CONFIDENCE))
    codes = {section.section_code: section for section in sections}
    required = REQUIRED_CODES.get(form_family, ())
    if any(code not in codes for code in required):
        report.warnings.append(
            QualityWarning("required_sections", ErrorCode.PARSE_SECTION_LOW_CONFIDENCE)
        )
    flagged = [
        section
        for code, section in codes.items()
        if (code in required or code in ("10K.ITEM_7", "10K.ITEM_8"))
        and FLAG_INCORPORATED_BY_REFERENCE in section.flags
    ]
    if flagged:
        report.warnings.append(
            QualityWarning("incorporated_by_reference", ErrorCode.PARSE_INCORPORATED_BY_REFERENCE)
        )


__all__ = ["QualityReport", "QualityWarning", "document_chars", "evaluate_quality"]
