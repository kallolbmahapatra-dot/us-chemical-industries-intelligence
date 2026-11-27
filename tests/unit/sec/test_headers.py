"""SEC-U-07: the index-headers parser on the synthetic fixtures and on malformed pages."""

from __future__ import annotations

from datetime import date

import pytest

from cii.sec.headers import MAX_HEADER_CHARS, HeaderParseError, parse_index_headers
from tests.fakes.sec import fixture_text

SINGLE = "0009990099-26-000040-index-headers.html"
CO_REGISTRANT = "0009990001-26-000050-index-headers.html"


def _reason(page: str) -> str:
    with pytest.raises(HeaderParseError) as excinfo:
        parse_index_headers(page)
    return excinfo.value.reason


def test_a_single_filer_header_yields_the_filer_dates_items_and_every_document() -> None:
    parsed = parse_index_headers(fixture_text(SINGLE))
    assert parsed.accession_number == "0009990099-26-000040"
    assert parsed.submission_type == "8-K"
    assert parsed.period_of_report == date(2026, 4, 28)
    assert parsed.filed_as_of_date == date(2026, 4, 28)
    assert parsed.date_as_of_change == date(2026, 4, 28)
    assert parsed.item_information == [
        "Results of Operations and Financial Condition",
        "Financial Statements and Exhibits",
    ]
    [filer] = parsed.filers
    assert (filer.ordinal, filer.cik, filer.conformed_name) == (
        1, "0009990001", "SYNTHETIC POLYMERS CORP"
    )
    assert (filer.sic, filer.state_of_incorporation, filer.fiscal_year_end_mmdd) == (
        "2821", "DE", "1231"
    )
    assert (filer.form_type, filer.file_number, filer.film_number) == (
        "8-K", "001-99001", "26900040"
    )
    assert [(d.sequence, d.sec_document_type, d.file_name, d.description) for d in
            parsed.documents] == [
        (1, "8-K", "d900040d8k.htm", "8-K"),
        (2, "EX-99.1", "d900040dex991.htm", "EX-99.1"),
        (3, "GRAPHIC", "g900040logo.jpg", "GRAPHIC"),
    ]
    # the accession prefix (a filing agent) is not among the filers
    assert "0009990099" not in {f.cik for f in parsed.filers}


def test_a_co_registrant_header_yields_every_filer_section_in_header_order() -> None:
    parsed = parse_index_headers(fixture_text(CO_REGISTRANT))
    assert [(f.ordinal, f.cik, f.conformed_name, f.sic, f.file_number) for f in parsed.filers] == [
        (1, "0009990001", "SYNTHETIC POLYMERS CORP", "2821", "001-99001"),
        (2, "0009990002", "SYNTHETIC POLYMERS OPERATING CO", "2821", "001-99002"),
    ]
    # the FORMER COMPANY subsection of the first filer does not leak into either filer
    assert all(f.conformed_name != "SYNTHETIC RESINS INC" for f in parsed.filers)
    assert parsed.date_as_of_change == date(2026, 6, 3)
    assert [d.file_name for d in parsed.documents] == ["syn-8k-20260601.htm", "syn-ex991.htm"]


def test_html_escaped_and_entity_encoded_values_are_decoded_once() -> None:
    page = fixture_text(SINGLE).replace("SYNTHETIC POLYMERS CORP", "A &amp;amp; B CORP")
    assert parse_index_headers(page).filers[0].conformed_name == "A &amp; B CORP"


def _replace(old: str, new: str) -> str:
    page = fixture_text(SINGLE)
    assert old in page
    return page.replace(old, new)


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        ("&lt;SEC-HEADER&gt;", "&lt;NOT-A-HEADER&gt;", "sec_header_missing"),
        ("ACCESSION NUMBER:\t\t0009990099-26-000040", "ACCESSION NUMBER:\t\t9990099-26-40",
         "accession_invalid"),
        ("ACCESSION NUMBER:", "ACCESSION NO:", "accession_invalid"),
        ("CONFORMED SUBMISSION TYPE:", "SUBMISSION:", "submission_type_missing"),
        ("FILED AS OF DATE:\t\t20260428", "FILED AS OF DATE:\t\t20261345",
         "filed_as_of_date_invalid"),
        ("FILED AS OF DATE:", "FILED ON:", "filed_as_of_date_missing"),
        ("FILER:\n", "SUBJECT COMPANY:\n", "filers_missing"),
        ("CENTRAL INDEX KEY:\t\t\t0009990001", "CENTRAL INDEX KEY:\t\t\t9990001",
         "filer_cik_invalid"),
        ("COMPANY CONFORMED NAME:", "COMPANY NAME:", "filer_name_missing"),
        (">d900040d8k.htm</a>", ">../../etc/passwd</a>", "document_name_invalid"),
        (">d900040d8k.htm</a>", ">sub/dir.htm</a>", "document_name_invalid"),
        (">d900040d8k.htm</a>", ">https://evil.example/x</a>", "document_name_invalid"),
        ("&lt;SEQUENCE&gt;1", "&lt;SEQUENCE&gt;one", "document_sequence_invalid"),
        ("&lt;TYPE&gt;8-K\n", "", "document_incomplete"),
        ("&lt;/DOCUMENT&gt;\n&lt;DOCUMENT&gt;\n&lt;TYPE&gt;EX-99.1",
         "&lt;DOCUMENT&gt;\n&lt;TYPE&gt;EX-99.1", "document_unterminated"),
    ],
)
def test_malformed_headers_are_refused_with_a_reason(old: str, new: str, reason: str) -> None:
    assert _reason(_replace(old, new)) == reason


def test_oversized_pages_and_overlong_lines_are_refused_before_parsing() -> None:
    assert _reason("x" * (MAX_HEADER_CHARS + 1)) == "too_large"
    assert _reason("&lt;SEC-HEADER&gt;\n" + "A" * 5000) == "line_too_long"


def test_text_sections_are_never_interpreted() -> None:
    injected = _replace(
        "&lt;TEXT&gt;\n&lt;/TEXT&gt;",
        "&lt;TEXT&gt;\n&lt;FILENAME&gt;../../evil\n&lt;TYPE&gt;EX-99\nFILER:\n"
        "CENTRAL INDEX KEY: 0000000666\n&lt;/TEXT&gt;",
    )
    parsed = parse_index_headers(injected)
    assert parsed.documents[0].file_name == "d900040d8k.htm"
    assert parsed.documents[0].sec_document_type == "8-K"
    assert len(parsed.filers) == 1


def test_real_edgar_pages_whose_text_sections_are_never_closed_parse_every_document() -> None:
    # The shape of live sec.gov index-headers pages (observed 2026-11-27 on Dow Inc.'s 10-K,
    # 0001751788-26-000018): each block is <TYPE>, <SEQUENCE>, <FILENAME>, <DESCRIPTION>,
    # <TEXT>, a link to the file, then </DOCUMENT> -- there is no </TEXT>.
    reference = parse_index_headers(fixture_text(SINGLE))
    real_shape = fixture_text(SINGLE).replace("&lt;/TEXT&gt;\n", "")
    assert "&lt;/TEXT&gt;" not in real_shape
    parsed = parse_index_headers(real_shape)
    assert [d.file_name for d in parsed.documents] == [d.file_name for d in reference.documents]
    assert len(parsed.documents) >= 2
    assert parsed.filers == reference.filers


def test_an_empty_or_non_header_page_is_refused() -> None:
    assert _reason("") == "sec_header_missing"
    assert _reason("<html><body>Not Found</body></html>") == "sec_header_missing"
