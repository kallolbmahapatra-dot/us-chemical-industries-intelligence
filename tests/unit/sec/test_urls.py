"""SEC-U-01 / SEC-T-08: ``EdgarUrls`` builds URLs only from validated components (K §8)."""

from __future__ import annotations

import re

import pytest

from cii.contracts.enums import ErrorCode
from cii.contracts.errors import SecError
from cii.contracts.filing import archive_directory_url
from cii.sec.api import SecUrls
from cii.sec.urls import EdgarUrls, require_sec_url

URLS = EdgarUrls()
DOW_CHEM = "0000029915"
AGENT_ACCESSION = "0001193125-26-352325"
SEC_URL = re.compile(r"^https://(www|data)\.sec\.gov/")
ARCHIVE_URL = re.compile(r"^https://www\.sec\.gov/Archives/edgar/data/")


def _refused(call: object, *args: object) -> SecError:
    with pytest.raises(SecError) as excinfo:
        call(*args)  # type: ignore[operator]
    error = excinfo.value
    assert error.code is ErrorCode.SEC_SCHEMA_MISMATCH and error.retryable is False
    assert error.details["component"] == "sec_urls"
    return error


def test_edgar_urls_implements_the_sec_urls_protocol() -> None:
    assert isinstance(URLS, SecUrls)


def test_data_api_urls_use_the_zero_padded_cik() -> None:
    assert URLS.submissions(DOW_CHEM) == "https://data.sec.gov/submissions/CIK0000029915.json"
    assert URLS.companyfacts(DOW_CHEM) == (
        "https://data.sec.gov/api/xbrl/companyfacts/CIK0000029915.json"
    )
    assert URLS.companyconcept(DOW_CHEM, "us-gaap", "Revenues") == (
        "https://data.sec.gov/api/xbrl/companyconcept/CIK0000029915/us-gaap/Revenues.json"
    )
    assert URLS.submissions_page("CIK0000029915-submissions-001.json") == (
        "https://data.sec.gov/submissions/CIK0000029915-submissions-001.json"
    )


def test_archive_urls_use_the_integer_form_of_the_given_cik_not_the_accession_prefix() -> None:
    directory = "https://www.sec.gov/Archives/edgar/data/29915/000119312526352325/"
    assert URLS.filing_directory(DOW_CHEM, AGENT_ACCESSION) == directory
    assert URLS.filing_index_headers(DOW_CHEM, AGENT_ACCESSION) == (
        directory + "0001193125-26-352325-index-headers.html"
    )
    assert URLS.filing_index_page(DOW_CHEM, AGENT_ACCESSION) == (
        directory + "0001193125-26-352325-index.html"
    )
    assert URLS.filing_index_json(DOW_CHEM, AGENT_ACCESSION) == directory + "index.json"
    assert URLS.document(DOW_CHEM, AGENT_ACCESSION, "d123456" + "dnpx.htm") == (
        directory + "d123456" + "dnpx.htm"
    )
    assert URLS.document(DOW_CHEM, AGENT_ACCESSION, "xslF345X05/primary_doc.xml") == (
        directory + "xslF345X05/primary_doc.xml"
    )
    # the same expression the DDL constraint ck_archive_url_cik checks
    assert URLS.filing_directory(DOW_CHEM, AGENT_ACCESSION) == archive_directory_url(
        DOW_CHEM, AGENT_ACCESSION
    )


def test_every_built_url_passes_the_allowlist_check_and_the_contract_patterns() -> None:
    built = [
        URLS.submissions(DOW_CHEM),
        URLS.companyfacts(DOW_CHEM),
        URLS.companyconcept(DOW_CHEM, "dei", "EntityCommonStockSharesOutstanding"),
        URLS.submissions_page("CIK0000029915-submissions-012.json"),
        URLS.bulk_submissions(),
    ]
    archive = [
        URLS.filing_directory(DOW_CHEM, AGENT_ACCESSION),
        URLS.filing_index_headers(DOW_CHEM, AGENT_ACCESSION),
        URLS.filing_index_json(DOW_CHEM, AGENT_ACCESSION),
        URLS.filing_index_page(DOW_CHEM, AGENT_ACCESSION),
        URLS.document(DOW_CHEM, AGENT_ACCESSION, "dow-20260630.htm"),
    ]
    for url in built + archive:
        assert require_sec_url(url) == url and SEC_URL.match(url)
    for url in archive:
        assert ARCHIVE_URL.match(url)


@pytest.mark.parametrize(
    "cik",
    [
        "29915",
        "00000299150",
        "0000000000",
        " 0000029915",
        "0000029915\n",
        "000002991a",
        "０００００２９９１５",
        29915,
        None,
        "../../../x",
    ],
)
def test_invalid_ciks_are_refused_before_a_url_exists(cik: object) -> None:
    error = _refused(URLS.submissions, cik)
    assert error.details["failure"] == "invalid_cik"
    _refused(URLS.filing_directory, cik, AGENT_ACCESSION)


@pytest.mark.parametrize(
    "accession",
    ["000119312526352325", "0001193125-26-35232", "0001193125-26-352325\n", "../0001193125-26"],
)
def test_invalid_accessions_are_refused(accession: str) -> None:
    error = _refused(URLS.filing_index_headers, DOW_CHEM, accession)
    assert error.details["failure"] == "invalid_accession"


@pytest.mark.parametrize(
    "name",
    [
        "../../etc/passwd",
        "..",
        ".hidden.htm",
        "a/b.htm",
        "/abs.htm",
        "%2e%2e/x.htm",
        "x.htm?download=1",
        "x.htm#frag",
        "https://evil.example/x.htm",
        "//evil.example/x.htm",
        "name with space.htm",
        "x\\y.htm",
        "x.htm\n",
        "xslF345X05/../secret.xml",
        "xsl/primary_doc.xml",
        "",
        "a" * 201,
        "ｄｏｃ.htm",
    ],
)
def test_ssrf_attempts_through_document_names_are_refused(name: str) -> None:
    error = _refused(URLS.document, DOW_CHEM, AGENT_ACCESSION, name)
    assert error.details["failure"] == "invalid_document_name"
    assert name not in str(error) or name == ""


@pytest.mark.parametrize(
    "file_name",
    [
        "CIK0000029915.json",
        "../CIK0000029915-submissions-001.json",
        "CIK0000029915-submissions-001.json/../../x",
        "CIK29915-submissions-001.json",
        "CIK0000029915-submissions-1.json",
        "https://data.sec.gov/submissions/CIK0000029915-submissions-001.json",
    ],
)
def test_submissions_page_names_must_be_exactly_the_observed_pattern(file_name: str) -> None:
    error = _refused(URLS.submissions_page, file_name)
    assert error.details["failure"] == "invalid_submissions_page"


@pytest.mark.parametrize(
    ("taxonomy", "tag"),
    [("../us-gaap", "Revenues"), ("us-gaap/x", "Revenues"), ("US-GAAP", "Revenues"),
     ("us-gaap", "Revenues.json"), ("us-gaap", "../Revenues"), ("us-gaap", "")],
)
def test_taxonomy_and_tag_slugs_are_validated(taxonomy: str, tag: str) -> None:
    _refused(URLS.companyconcept, DOW_CHEM, taxonomy, tag)


@pytest.mark.parametrize(
    "url",
    [
        "http://www.sec.gov/Archives/edgar/data/29915/",
        "https://evil.example/Archives/edgar/data/29915/",
        "https://www.sec.gov.evil.example/x",
        "https://user:pw@www.sec.gov/x",
        "https://www.sec.gov:8443/x",
        "https://www.sec.gov/x?y=1",
        "https://www.sec.gov/x#y",
        "https://www.sec.gov/Archives/../x",
        "https://www.sec.gov/Archives//x",
        "https://www.sec.gov/Archives/%2e%2e/x",
        "https://www.sec.gov/Archives\\x",
        "https://169.254.169.254/latest/meta-data/",
        "file:///etc/passwd",
    ],
)
def test_the_request_side_check_refuses_anything_but_plain_sec_urls(url: str) -> None:
    _refused(require_sec_url, url)
