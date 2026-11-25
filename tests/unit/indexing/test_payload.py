"""Payload builder (AMB-08 payload.v1) and the D11 fiscal-year rule (register §4)."""

from __future__ import annotations

from datetime import date

import pytest

from cii.contracts.enums import FormFamily
from cii.contracts.ids import issuer_id_for
from cii.indexing.fiscal_year import derive_fiscal_year, parse_fye, single_fye
from cii.indexing.payload import PayloadBuildError, build_payload, fiscal_year_for
from tests.unit.indexing.builders import FakeSecUrls, make_chunk, make_filing

ACME, BETA = "0000012345", "0000067890"


def url(filing, name: str = "main.htm") -> str:  # noqa: ANN001 - test helper
    return FakeSecUrls().document(filing.archive_cik, filing.accession_number, name)


def build(filing, fixture, *, issuer_ids=None, document_url=None):  # noqa: ANN001, ANN202
    ids = issuer_ids if issuer_ids is not None else [l.issuer_id for l in filing.linked_issuers]
    return build_payload(
        chunk=fixture.chunk,
        text=fixture.text,
        filing=filing,
        issuer_ids=ids,
        document_url=document_url or url(filing),
    )


def test_payload_carries_registry_data_verbatim_text_and_lexical_text() -> None:
    filing = make_filing()
    fixture = make_chunk(filing, "  Net sales rose 4%.\n")
    payload = build(filing, fixture)
    assert payload.chunk_id == fixture.chunk.chunk_id
    assert payload.text == "  Net sales rose 4%.\n"  # verbatim: never stripped
    assert payload.lexical_text == fixture.text.embed_text
    assert payload.text_sha256 == fixture.chunk.text_sha256
    assert payload.embed_text_sha256 == fixture.chunk.embed_text_sha256
    assert payload.issuer_ids == [issuer_id_for(ACME)] and payload.ciks == [ACME]
    assert payload.issuer_names == ["Acme Chemical Corp"]
    assert payload.archive_cik == ACME
    assert payload.filing_date_int == 20250220
    assert payload.report_period_end_int == 20241231
    assert payload.fiscal_year == 2024
    assert payload.section_code == "10K.ITEM_7"
    assert payload.locator == fixture.chunk.locator
    assert payload.sec_document_url == url(filing)
    assert payload.sec_filing_index_url == filing.sec_filing_index_url
    assert payload.doc_status.value == "active"


def test_unknown_period_keys_are_omitted_from_the_stored_payload() -> None:
    filing = make_filing(form="8-K", report_date=None)
    stored = build(filing, make_chunk(filing, "Item 2.02 results.")).to_qdrant_payload()
    assert "report_period_end_int" not in stored
    assert "fiscal_year" not in stored


def test_co_registrant_issuers_are_ordered_by_header_ordinal_with_aligned_ciks() -> None:
    filing = make_filing(ciks=(BETA, ACME), archive_cik=ACME)
    payload = build(filing, make_chunk(filing, "Joint report text."),
                    issuer_ids=[issuer_id_for(ACME), issuer_id_for(BETA)])
    assert payload.ciks == [BETA, ACME]
    assert payload.issuer_ids == [issuer_id_for(BETA), issuer_id_for(ACME)]
    assert payload.issuer_names == ["Beta Polymers Inc", "Acme Chemical Corp"]
    assert payload.archive_cik == ACME


@pytest.mark.parametrize(
    ("case", "reason"),
    [
        ("unverified", "archive_cik_unverified"),
        ("no_links", "issuer_links_missing"),
        ("unknown_issuer", "issuer_cik_unknown"),
        ("tampered_text", "text_hash_mismatch"),
        ("tampered_embed", "embed_text_hash_mismatch"),
        ("other_filing", "filing_mismatch"),
        ("foreign_url", "payload_invalid"),
    ],
)
def test_payload_failures_carry_a_reason_code(case: str, reason: str) -> None:
    filing = make_filing()
    fixture = make_chunk(filing, "Some text.")
    kwargs: dict = {}
    if case == "unverified":
        filing = make_filing(verified=False)
        kwargs["document_url"] = "https://www.sec.gov/Archives/edgar/data/12345/x/main.htm"
    elif case == "no_links":
        kwargs["issuer_ids"] = []
    elif case == "unknown_issuer":
        kwargs["issuer_ids"] = [issuer_id_for(BETA)]
    elif case == "tampered_text":
        fixture.text = fixture.text.model_copy(update={"text": "Other text."})
    elif case == "tampered_embed":
        fixture.text = fixture.text.model_copy(update={"embed_text": "Other header\n\nSome text."})
    elif case == "other_filing":
        filing = make_filing(accession="0000012345-25-000002")
    elif case == "foreign_url":
        kwargs["document_url"] = "https://www.sec.gov/Archives/edgar/data/99/000001234525000001/x.htm"
    with pytest.raises(PayloadBuildError) as excinfo:
        build(filing, fixture, **kwargs)
    assert excinfo.value.reason == reason


# --- D11 fiscal-year rule ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("form", "report_date", "fye", "expected"),
    [
        ("10-K", date(2024, 12, 31), "1231", 2024),
        ("10-K/A", date(2024, 12, 31), "1231", 2024),
        ("10-K", date(2024, 9, 28), "0930", 2024),  # 52/53-week year ending near the FYE
        ("10-K", date(2025, 1, 2), "1231", None),  # 52/53-week end in the next calendar year
        ("10-K", date(2024, 6, 30), "1231", None),  # period end does not match the FYE
        ("10-Q", date(2024, 12, 31), "0930", 2025),
        ("10-Q", date(2024, 6, 30), "1231", 2024),
        ("10-Q", date(2024, 3, 30), "1231", 2024),
        ("10-Q", date(2024, 9, 29), "0930", None),  # a quarter end at the FYE is ambiguous
        ("20-F", date(2024, 12, 31), "1231", 2024),
        ("10-KT", date(2024, 12, 31), "1231", None),  # transition report
        ("10-QT", date(2024, 6, 30), "1231", None),
        ("8-K", date(2024, 12, 31), "1231", None),
        ("6-K", date(2024, 12, 31), "1231", None),
        ("10-K", None, "1231", None),
        ("10-K", date(2024, 12, 31), None, None),
        ("10-K", date(2025, 2, 28), "0229", 2025),  # Feb 29 FYE in a non-leap year
        ("10-K", date(2024, 2, 29), "0229", 2024),
    ],
)
def test_fiscal_year_rule(form: str, report_date: date | None, fye: str | None,
                          expected: int | None) -> None:
    from cii.contracts.filing import form_family_of

    assert derive_fiscal_year(
        form=form,
        form_family=form_family_of(form),
        report_date=report_date,
        fiscal_year_end=parse_fye(fye),
    ) == expected


@pytest.mark.parametrize("raw", ["1332", "0230", "13", "abcd", "", None])
def test_invalid_fiscal_year_ends_are_unknown(raw: str | None) -> None:
    assert parse_fye(raw) is None


def test_conflicting_co_registrant_fyes_are_ambiguous() -> None:
    assert single_fye(["1231", "0930"]) is None
    assert single_fye(["1231", "1231"]) == (12, 31)
    assert single_fye([]) is None
    filing = make_filing(ciks=(ACME, BETA), fye=["1231", "0930"])
    assert fiscal_year_for(filing) is None


def test_fiscal_year_needs_a_verified_header() -> None:
    assert fiscal_year_for(make_filing(verified=False)) is None
    assert fiscal_year_for(make_filing(header=False)) is None
    assert fiscal_year_for(make_filing()) == 2024


def test_non_periodic_families_never_get_a_fiscal_year() -> None:
    for family in (FormFamily.form_8k, FormFamily.NT, FormFamily.DEF14A, FormFamily.OTHER):
        assert derive_fiscal_year(
            form="X", form_family=family, report_date=date(2024, 12, 31), fiscal_year_end=(12, 31)
        ) is None
