"""H §1.2-§1.3 sectioners: codes, TOC suppression, selection, flags, confidence, fallbacks."""

from __future__ import annotations

import pytest

from cii.contracts.enums import Confidence, ErrorCode, FormFamily, SectionExtractionMethod
from cii.contracts.errors import ParseError
from cii.ingestion.models import DocumentRole, NormalizedDocument, SectioningResult
from cii.ingestion.sectioners import sectionize
from tests.unit.ingestion.helpers import normalize, sectioned

FILLER = (
    "The synthetic registrant manufactures resins and coatings and sells them to industrial "
    "customers under supply agreements that renew every year. "
)


def body(chars: int) -> str:
    return "<p>" + (FILLER * (chars // len(FILLER) + 1))[:chars].strip() + "</p>"


def heading(text: str) -> str:
    return f"<p><b>{text}</b></p>"


def html(*parts: str) -> str:
    return "<html><body>" + "".join(parts) + "</body></html>"


def run(
    document: str, family: FormFamily = FormFamily.form_10k, **kwargs: object
) -> tuple[NormalizedDocument, SectioningResult]:
    doc = normalize(document)
    role = kwargs.pop("role", DocumentRole.primary)
    return doc, sectionize(doc, form_family=family, role=role, **kwargs)  # type: ignore[arg-type]


def codes(result: SectioningResult) -> list[str]:
    return [section.section_code for section in result.sections]


TOC = [heading(f"Item {n}. Title {n}") for n in ("1", "1A", "2", "3", "7", "8")]


def test_sections_tile_every_content_block_exactly_once() -> None:
    for name, family, role in (
        ("synthetic_10k.htm", FormFamily.form_10k, DocumentRole.primary),
        ("synthetic_10q.htm", FormFamily.form_10q, DocumentRole.primary),
        ("synthetic_8k.htm", FormFamily.form_8k, DocumentRole.primary),
        ("synthetic_ex13.htm", FormFamily.form_10k, DocumentRole.exhibit_13),
    ):
        doc, result, _rows = sectioned(name, family, role)
        for block in doc.content_blocks:
            owners = [s for s in result.sections if s.char_start <= block.char_start < s.char_end]
            assert len(owners) == 1, (name, block.text[:40])
        for previous, section in zip(result.sections, result.sections[1:], strict=False):
            assert doc.text[previous.char_end : section.char_start] == "\n\n"


def test_a_toc_run_of_six_headings_is_suppressed_and_the_body_items_are_chosen() -> None:
    doc, result = run(
        html(
            *TOC,
            heading("Item 1. Business"),
            body(6000),
            heading("Item 1A. Risk Factors"),
            body(6000),
            heading("Item 7. Management's Discussion and Analysis"),
            body(6000),
            heading("Item 8. Financial Statements"),
            body(6000),
        )
    )
    assert len(result.toc_blocks) == 6
    assert codes(result) == ["10K.COVER", "10K.ITEM_1", "10K.ITEM_1A", "10K.ITEM_7", "10K.ITEM_8"]
    assert result.confidence is Confidence.high
    cover = result.sections[0]
    assert doc.text[cover.char_start : cover.char_end].startswith("Item 1. Title 1")


def test_five_headings_are_not_a_toc() -> None:
    _doc, result = run(
        html(*TOC[:5], heading("Item 1. Business"), body(3000), heading("Item 7. MD&A"), body(3000))
    )
    assert result.toc_blocks == ()


def test_duplicates_prefer_the_candidate_followed_by_the_most_content() -> None:
    _doc, result = run(
        html(
            heading("Item 1. Business"),
            body(3000),
            heading("Item 7. Management's Discussion"),
            body(80),  # a cross-reference heading
            heading("Item 1A. Risk Factors"),
            body(3000),
            heading("Item 7. Management's Discussion and Analysis"),
            body(5000),
            heading("Item 8. Financial Statements"),
            body(3000),
        )
    )
    assert codes(result) == ["10K.ITEM_1", "10K.ITEM_1A", "10K.ITEM_7", "10K.ITEM_8"]
    item7 = result.sections[2]
    assert item7.section_title == "Item 7. Management's Discussion and Analysis"
    assert "duplicate_heading" in item7.flags
    assert result.order_violation is False  # the stray heading's code was chosen elsewhere


def test_an_item_that_cannot_fit_the_monotonic_order_demotes_confidence_to_low() -> None:
    _doc, result = run(
        html(
            heading("Item 7. Management's Discussion"),
            body(4000),
            heading("Item 1. Business"),
            body(4000),
            heading("Item 1A. Risk Factors"),
            body(4000),
            heading("Item 8. Financial Statements"),
            body(4000),
        )
    )
    assert result.order_violation is True
    assert result.confidence is Confidence.low
    assert "10K.ITEM_7" not in result.items_found


def test_confidence_levels_and_unsectioned_fallback() -> None:
    _doc, medium = run(
        html(
            heading("Item 1. Business"),
            body(2000),
            heading("Item 2. Properties"),
            body(2000),
            heading("Item 3. Legal Proceedings"),
            body(2000),
        )
    )
    assert medium.confidence is Confidence.medium  # >= 3 items but not 1, 1A, 7, 8
    _doc, low = run(html(heading("Item 1. Business"), body(2000)))
    assert low.confidence is Confidence.low
    assert low.extraction_method is SectionExtractionMethod.item_heading_regex
    _doc, poor_coverage = run(
        html(
            body(30000),
            heading("Item 1. Business"),
            body(500),
            heading("Item 1A. Risks"),
            body(500),
            heading("Item 7. MD&A"),
            body(500),
            heading("Item 8. Statements"),
            body(500),
        )
    )
    assert poor_coverage.confidence is Confidence.medium  # items in order, coverage < 60 %
    doc, none = run(html(heading("Overview"), body(2000)))
    assert none.extraction_method is SectionExtractionMethod.unsectioned
    assert none.confidence is Confidence.low
    (only,) = none.sections
    assert only.section_code == "10K.UNSECTIONED"
    assert (only.char_start, only.char_end) == (0, len(doc.text))


def test_flags_incorporated_by_reference_stub_and_table_heavy() -> None:
    table = (
        "<table>"
        + "".join(
            f"<tr><td>Line {i}</td><td>{1000 + i:,}</td><td>{900 + i:,}</td></tr>"
            for i in range(40)
        )
        + "</table>"
    )
    _doc, result = run(
        html(
            heading("Item 1. Business"),
            body(2000),
            heading("Item 7. Management's Discussion"),
            "<p>The information is incorporated by reference to Exhibit 13 of this report.</p>",
            heading("Item 8. Financial Statements"),
            "<p>Totals.</p>",
            table,
            heading("Item 9. Changes in Accountants"),
            "<p>None.</p>",
        )
    )
    flags = {s.section_code: s.flags for s in result.sections}
    assert "incorporated_by_reference" in flags["10K.ITEM_7"]
    assert "stub" in flags["10K.ITEM_9"] and "incorporated_by_reference" not in flags["10K.ITEM_9"]
    assert "table_heavy" in flags["10K.ITEM_8"]
    assert flags["10K.ITEM_1"] == ()


def test_toc_hyperlinks_anchor_items_even_when_the_heading_is_not_bold() -> None:
    _doc, result = run(
        html(
            '<p><a href="#i1">Item 1. Business</a></p>',
            heading("Item 1. Business"),
            body(2000),
            '<p id="i7">Item 7. Management\'s Discussion and Analysis</p>',
            body(2000),
        )
    )
    by_code = {s.section_code: s for s in result.sections}
    assert by_code["10K.ITEM_1"].extraction_method is SectionExtractionMethod.item_heading_regex
    assert "10K.ITEM_7" not in by_code  # a plain paragraph is no candidate without a TOC link
    _doc, linked = run(
        html(
            '<p><a href="#i7">Item 7. MD&amp;A</a></p>',
            heading("Item 1. Business"),
            body(2000),
            '<p id="i7">Item 7. Management\'s Discussion and Analysis</p>',
            body(2000),
        )
    )
    item7 = next(s for s in linked.sections if s.section_code == "10K.ITEM_7")
    assert item7.extraction_method is SectionExtractionMethod.toc_anchor


def test_item_heading_without_title_takes_the_following_heading_as_title() -> None:
    _doc, result = run(
        html(heading("ITEM 7."), heading("MANAGEMENT'S DISCUSSION AND ANALYSIS"), body(2000))
    )
    assert result.sections[0].section_title == "ITEM 7. MANAGEMENT'S DISCUSSION AND ANALYSIS"


def test_ten_q_tracks_parts_and_infers_them_when_part_headings_are_missing() -> None:
    _doc, result, _rows = sectioned("synthetic_10q.htm", FormFamily.form_10q)
    assert result.items_found == (
        "10Q.P1_ITEM_1",
        "10Q.P1_ITEM_2",
        "10Q.P1_ITEM_3",
        "10Q.P1_ITEM_4",
        "10Q.P2_ITEM_1",
        "10Q.P2_ITEM_1A",
        "10Q.P2_ITEM_2",
        "10Q.P2_ITEM_6",
    )
    assert result.sections[1].heading_path[0] == "PART I — FINANCIAL INFORMATION"
    _doc, inferred = run(
        html(
            heading("Item 1. Financial Statements"),
            body(2000),
            heading("Item 2. MD&A"),
            body(2000),
            heading("Item 1. Legal Proceedings"),
            body(800),
            heading("Item 1A. Risk Factors"),
            body(800),
        ),
        FormFamily.form_10q,
    )
    assert inferred.items_found == (
        "10Q.P1_ITEM_1",
        "10Q.P1_ITEM_2",
        "10Q.P2_ITEM_1",
        "10Q.P2_ITEM_1A",
    )
    assert inferred.confidence is Confidence.high


def test_eight_k_items_confidence_follows_the_reported_items() -> None:
    _doc, high, _rows = sectioned("synthetic_8k.htm", FormFamily.form_8k, items=("2.02", "9.01"))
    assert codes(high) == ["8K.UNSECTIONED", "8K.ITEM_2_02", "8K.ITEM_9_01", "8K.SIGNATURES"]
    assert high.confidence is Confidence.high
    _doc, medium, _rows = sectioned(
        "synthetic_8k.htm", FormFamily.form_8k, items=("2.02", "7.01", "9.01")
    )
    assert medium.confidence is Confidence.medium
    _doc, none = run(html(body(1500)), FormFamily.form_8k)
    assert codes(none) == ["8K.UNSECTIONED"]
    assert none.extraction_method is SectionExtractionMethod.unsectioned


def test_exhibit_sectioners() -> None:
    _doc, ex99, _rows = sectioned("synthetic_ex99.htm", FormFamily.form_8k, DocumentRole.exhibit_99)
    assert codes(ex99) == ["EX99.BODY"]
    assert ex99.sections[0].extraction_method is SectionExtractionMethod.heading_fallback
    _doc, ex13, _rows = sectioned(
        "synthetic_ex13.htm", FormFamily.form_10k, DocumentRole.exhibit_13
    )
    assert codes(ex13) == ["EX13.BODY", "EX13.MDA", "EX13.FINANCIAL_STATEMENTS", "EX13.NOTES"]
    assert ex13.confidence is Confidence.high
    _doc, partial = run(
        html(heading("Management's Discussion"), body(1000)), role=DocumentRole.exhibit_13
    )
    assert partial.confidence is Confidence.low


def test_unsupported_forms_and_empty_documents_are_refused() -> None:
    doc = normalize(html(body(500)))
    with pytest.raises(ParseError) as excinfo:
        sectionize(doc, form_family=FormFamily.form_20f, role=DocumentRole.primary)
    assert excinfo.value.code is ErrorCode.PARSE_UNSUPPORTED_FORMAT
    with pytest.raises(ParseError) as excinfo:
        sectionize(normalize(html()), form_family=FormFamily.form_10k, role=DocumentRole.primary)
    assert excinfo.value.code is ErrorCode.PARSE_EMPTY_DOCUMENT


def test_sectioning_is_deterministic() -> None:
    first = sectioned("synthetic_10k.htm", FormFamily.form_10k)[1]
    second = sectioned("synthetic_10k.htm", FormFamily.form_10k)[1]
    assert first == second
