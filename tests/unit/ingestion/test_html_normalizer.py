"""H §1.1 normalizer: decoding decisions, cleaning, blocks, tables, anchors, page hints, offsets."""

from __future__ import annotations

import pytest

from cii.contracts.enums import ErrorCode
from cii.contracts.errors import ParseError
from cii.contracts.ids import sha256_hex
from cii.ingestion.html_normalizer import (
    NORMALIZER_NAME,
    NORMALIZER_VERSION,
    HtmlNormalizer,
    amount_like,
    decode_document,
    detect_header_rows,
)
from cii.ingestion.models import PARAGRAPH_SEPARATOR, BlockType, NormalizedDocument
from tests.unit.ingestion.helpers import fixture_bytes, normalize


def _texts(doc: NormalizedDocument) -> list[str]:
    return [block.text for block in doc.content_blocks]


def test_offsets_reproduce_the_concatenated_text_for_every_fixture() -> None:
    for name in (
        "synthetic_10k.htm",
        "synthetic_10q.htm",
        "synthetic_8k.htm",
        "synthetic_ex99.htm",
    ):
        doc = normalize(fixture_bytes(name))
        assert doc.text == PARAGRAPH_SEPARATOR.join(_texts(doc))
        for block in doc.content_blocks:
            assert doc.text[block.char_start : block.char_end] == block.text
        for block in doc.blocks:
            assert 0 <= block.char_start <= block.char_end <= len(doc.text)


def test_hidden_content_scripts_styles_comments_and_the_ixbrl_header_are_dropped() -> None:
    doc = normalize(fixture_bytes("synthetic_10k.htm"))
    for hidden in (
        "HIDDEN REGISTRANT",
        "never visible",
        "must not appear",
        "font-size",
        "SYNTHETIC 10-K",
    ):
        assert hidden not in doc.text
    # ix:nonNumeric outside the hidden header is unwrapped and keeps its text.
    assert "Registrant name: Synthetic Polymers Corp.." in doc.text


def test_nbsp_becomes_space_and_whitespace_runs_collapse_without_case_folding() -> None:
    doc = normalize(
        "<html><body><p>Net  sales&nbsp;&nbsp;rose\n\t in   FY2025 ＡＢＣ</p></body></html>"
    )
    assert doc.text == "Net sales rose in FY2025 ABC"  # NFKC maps full-width letters


def test_decoding_prefers_the_http_header_then_meta_then_fallbacks() -> None:
    body = "<html><body><p>café “quoted”</p></body></html>"
    cp1252 = body.encode("cp1252")
    text, decision = decode_document(cp1252, "text/html; charset=windows-1252")
    assert (decision.source, decision.charset) == ("http_header", "cp1252")
    assert "café “quoted”" in text
    meta = b'<html><head><meta charset="windows-1252"></head>' + cp1252
    _, decision = decode_document(meta, None)
    assert (decision.source, decision.charset, decision.declared) == (
        "meta",
        "cp1252",
        "windows-1252",
    )
    # Undeclared bytes that are not UTF-8 fall back to Windows-1252.
    _, decision = decode_document(cp1252, None)
    assert (decision.source, decision.charset) == ("fallback", "cp1252")
    _, decision = decode_document(body.encode("utf-8"), "text/html")
    assert (decision.source, decision.charset) == ("fallback", "utf-8")


def test_latin1_labels_are_decoded_as_windows_1252_and_a_wrong_label_falls_back() -> None:
    data = "<p>“smart”</p>".encode("cp1252")
    text, decision = decode_document(data, "text/html; charset=ISO-8859-1")
    assert decision.charset == "cp1252" and "“smart”" in text
    # A declared UTF-8 label that does not decode falls through to the fallback chain.
    _, decision = decode_document(data, "text/html; charset=utf-8")
    assert (decision.source, decision.charset, decision.declared) == ("fallback", "cp1252", "utf-8")
    # A label naming a non-text codec is ignored.
    _, decision = decode_document(b"<p>plain</p>", "text/html; charset=rot13")
    assert decision.source == "fallback"


def test_byte_order_mark_wins_and_undecodable_bytes_fail_with_parse_decode_failed() -> None:
    _, decision = decode_document(b"\xef\xbb\xbf<p>x</p>", "text/html; charset=windows-1252")
    assert decision.source == "bom"
    with pytest.raises(ParseError) as excinfo:
        decode_document(b"<p>\x81\x8d\x8f\x90\x9d</p>", None)  # invalid in UTF-8 and cp1252
    assert excinfo.value.code is ErrorCode.PARSE_DECODE_FAILED


def test_headings_from_tags_bold_and_upper_case_lines() -> None:
    doc = normalize(
        "<html><body><h3>Overview</h3><p><b>Liquidity and Capital Resources</b></p>"
        "<p>ITEM 7. MANAGEMENT'S DISCUSSION</p><p>A normal sentence that is not a heading.</p>"
        "<ul><li>first bullet</li></ul></body></html>"
    )
    kinds = [(b.block_type, b.text) for b in doc.content_blocks]
    assert kinds == [
        (BlockType.heading, "Overview"),
        (BlockType.heading, "Liquidity and Capital Resources"),
        (BlockType.heading, "ITEM 7. MANAGEMENT'S DISCUSSION"),
        (BlockType.paragraph, "A normal sentence that is not a heading."),
        (BlockType.list_item, "first bullet"),
    ]
    assert doc.content_blocks[0].level == 3


def test_data_tables_render_pipe_rows_with_detected_headers_and_merged_cells() -> None:
    doc = normalize(
        "<html><body><table>"
        "<tr><th></th><th>2025</th><th>2024</th></tr>"
        "<tr><td>Net sales</td><td>$</td><td>1,234</td><td>$</td><td>1,100</td></tr>"
        "<tr><td>Net loss</td><td>$</td><td>(12</td><td>)</td><td></td><td>10%</td></tr>"
        "</table></body></html>"
    )
    (table,) = doc.content_blocks
    assert table.block_type is BlockType.table and table.table is not None
    assert (
        table.text == "| 2025 | 2024 |\n| Net sales | $1,234 | $1,100 |\n| Net loss | $(12) | 10% |"
    )
    assert table.table.header_rows == 1
    assert table.table.cells[1] == ("Net sales", "$1,234", "$1,100")


def test_layout_tables_and_single_row_tables_are_flattened_to_paragraphs() -> None:
    doc = normalize(
        "<html><body>"
        "<table><tr><td>First line</td></tr><tr><td></td><td>Second line</td></tr></table>"
        "<table><tr><td><b>Item 1A.</b></td><td><b>Risk Factors</b></td></tr></table>"
        "</body></html>"
    )
    assert [(b.block_type, b.text) for b in doc.content_blocks] == [
        (BlockType.paragraph, "First line"),
        (BlockType.paragraph, "Second line"),
        (BlockType.heading, "Item 1A. Risk Factors"),
    ]


def test_header_detection_rules() -> None:
    assert amount_like("$(1,234.5)") and amount_like("12%") and amount_like("—")
    assert not amount_like("2025") and not amount_like("Net sales")
    rows = [("", "Year ended"), ("2025", "2024"), ("Sales", "1", "2"), ("Costs", "3", "4")]
    assert detect_header_rows(rows) == 2
    assert detect_header_rows([("Name", "Title"), ("A", "B")]) == 0
    assert detect_header_rows([("Name", "Title"), ("A", "B")], marked=[True, False]) == 1
    assert detect_header_rows([("only",)]) == 0


def test_anchors_and_toc_links_are_recorded() -> None:
    doc = normalize(
        '<html><body><p><a href="#item7">Item 7. MD&amp;A</a></p><p>intro</p>'
        '<p><a name="item7"></a><b>Item 7. MD&amp;A</b></p><p>body text</p></body></html>'
    )
    toc, intro, heading, body = doc.content_blocks
    assert toc.links[0].target == "item7" and toc.links[0].text == "Item 7. MD&A"
    assert intro.html_anchor is None
    assert heading.anchors == ("item7",) and heading.html_anchor == "item7"
    assert body.html_anchor == "item7" and body.anchors == ()


def test_page_breaks_and_approximate_page_hints() -> None:
    doc = normalize(
        "<html><body><p>first page text</p><p>7</p>"
        '<hr style="page-break-after: always"/><p>second page text</p>'
        '<div style="page-break-before:always">third page</div></body></html>'
    )
    kinds = [b.block_type for b in doc.blocks]
    assert kinds == [
        BlockType.paragraph,
        BlockType.paragraph,
        BlockType.page_break,
        BlockType.paragraph,
        BlockType.page_break,
        BlockType.paragraph,
    ]
    assert doc.blocks[0].page_hint == "page 7 (approximate)"
    assert doc.blocks[3].page_hint is None  # no page number before the second break
    breaks = [b for b in doc.blocks if b.block_type is BlockType.page_break]
    assert all(b.char_start == b.char_end for b in breaks)
    assert breaks[0].char_start == doc.blocks[3].char_start


def test_plain_text_documents_split_on_blank_lines() -> None:
    doc = normalize(b"SECTION ONE\n\nFirst paragraph\nwraps here.\n\n\nSecond.", "text/plain")
    assert _texts(doc) == ["SECTION ONE", "First paragraph wraps here.", "Second."]
    assert doc.content_blocks[0].block_type is BlockType.heading


def test_size_bound_and_binary_formats_are_refused() -> None:
    with pytest.raises(ParseError) as excinfo:
        HtmlNormalizer(max_input_bytes=10).normalize(b"<p>" + b"x" * 20 + b"</p>")
    assert excinfo.value.code is ErrorCode.PARSE_UNSUPPORTED_FORMAT
    assert excinfo.value.details["reason"] == "too_large"
    with pytest.raises(ParseError) as excinfo:
        HtmlNormalizer().normalize(b"%PDF-1.7 binary")
    assert excinfo.value.details["reason"] == "binary_format"


def test_declared_entities_are_not_expanded() -> None:
    doc = normalize(
        b'<!DOCTYPE html [<!ENTITY xx SYSTEM "file:///etc/hostname"><!ENTITY yy "EXPANDED">]>'
        b"<html><body><p>a &xx; b &yy; c</p></body></html>"
    )
    assert "EXPANDED" not in doc.text and "&xx;" in doc.text


def test_trees_beyond_the_parser_limits_are_refused_not_silently_truncated() -> None:
    nested = b"<html><body>" + b"<div>" * 200 + b"nested text" + b"</div>" * 200 + b"</body></html>"
    assert normalize(nested).text == "nested text"  # iterative walk: no recursion limit
    deep = b"<html><body>" + b"<div>" * 5000 + b"deep text" + b"</div>" * 5000 + b"</body></html>"
    with pytest.raises(ParseError) as excinfo:
        normalize(deep)
    assert excinfo.value.details["reason"] == "resource_limit"


def test_jsonl_round_trip_header_and_tamper_detection() -> None:
    data = fixture_bytes("synthetic_10k.htm")
    doc = normalize(data)
    jsonl = doc.to_jsonl()
    header = doc.header_record()
    assert header["producer"] == f"{NORMALIZER_NAME}@{NORMALIZER_VERSION}"
    assert header["source_sha256"] == sha256_hex(data)
    assert header["text_sha256"] == sha256_hex(doc.text)
    again = NormalizedDocument.from_jsonl(jsonl)
    assert again.text == doc.text and again.blocks == doc.blocks and again.decode == doc.decode
    assert jsonl.count(b"Commission file number") == 1  # block text only, not a link
    tampered = jsonl.replace(b"Commission file number", b"Commission file numbex")
    with pytest.raises(ParseError):
        NormalizedDocument.from_jsonl(tampered)


def test_normalization_is_deterministic() -> None:
    data = fixture_bytes("synthetic_10q.htm")
    assert normalize(data).to_jsonl() == normalize(data).to_jsonl()
