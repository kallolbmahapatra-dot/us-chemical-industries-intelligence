"""Typed SEC responses (F §2.2). Synthetic documents with the real EDGAR field names."""

from __future__ import annotations

import copy
import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from cii.contracts.sec_payloads import (
    CompanyConceptDoc,
    CompanyFactsDoc,
    FilingDirectoryIndex,
    FilingDocument,
    FilingDocumentList,
    HeaderFiler,
    SecDownload,
    SecJson,
    SecParsed,
    SubmissionsDoc,
    SubmissionsFilingRow,
    SubmissionsPage,
    SubmissionsRecent,
)

SHA = "ab" + "0" * 62

# A synthetic issuer: the shape of https://data.sec.gov/submissions/CIK##########.json.
SUBMISSIONS: dict[str, Any] = {
    "cik": "0009999901",
    "entityType": "operating",
    "sic": "2821",
    "sicDescription": "Plastic Materials, Synth Resins & Nonvulcan Elastomers",
    "ownerOrg": "08 Industrial Applications and Services",
    "insiderTransactionForOwnerExists": 0,
    "insiderTransactionForIssuerExists": 1,
    "name": "Synthetic Polymers Inc.",
    "tickers": ["SYNP"],
    "exchanges": ["NYSE"],
    "ein": "000000000",
    "description": "",
    "website": "",
    "category": "Large accelerated filer",
    "fiscalYearEnd": "1231",
    "stateOfIncorporation": "DE",
    "stateOfIncorporationDescription": "DE",
    "addresses": {
        "mailing": {
            "street1": "1 SYNTHETIC WAY",
            "street2": None,
            "city": "MIDLAND",
            "stateOrCountry": "MI",
            "zipCode": "48674",
            "stateOrCountryDescription": "MI",
            "isForeignLocation": 0,
            "foreignStateTerritory": None,
            "country": None,
            "countryCode": None,
        },
        "business": {
            "street1": "1 SYNTHETIC WAY",
            "street2": None,
            "city": "MIDLAND",
            "stateOrCountry": "MI",
            "zipCode": "48674",
            "stateOrCountryDescription": "MI",
            "isForeignLocation": 0,
            "foreignStateTerritory": None,
            "country": None,
            "countryCode": None,
        },
    },
    "phone": "000-000-0000",
    "flags": "",
    "formerNames": [
        {
            "name": "Synthetic Holdings Inc.",
            "from": "2018-08-24T00:00:00.000Z",
            "to": "2019-04-01T00:00:00.000Z",
        }
    ],
    "filings": {
        "recent": {
            "accessionNumber": [
                "0009999901-26-000012",
                "0009999901-26-000007",
                "0001193125-25-270001",
                "0009999901-25-000031",
            ],
            "filingDate": ["2026-02-05", "2026-01-29", "2025-11-10", "2025-10-24"],
            "reportDate": ["2025-12-31", "2026-01-29", "", "2025-09-30"],
            "acceptanceDateTime": [
                "2026-02-05T16:31:12.000Z",
                "2026-01-29T06:02:44.000Z",
                "2025-11-10T17:01:00.000Z",
                "2025-10-24T16:15:09.000Z",
            ],
            "act": ["34", "34", "34", "34"],
            "form": ["10-K", "8-K", "NT 10-Q", "10-Q"],
            "fileNumber": ["001-99999", "001-99999", "001-99999", "001-99999"],
            "filmNumber": ["26500001", "26500002", "", "251300003"],
            "items": ["", "2.02,9.01", "", ""],
            "core_type": ["10-K", "8-K", "NT 10-Q", "10-Q"],
            "size": [18765432, 345678, 20123, 9876543],
            "isXBRL": [1, 1, 0, 1],
            "isInlineXBRL": [1, 1, 0, 1],
            "primaryDocument": [
                "synp-20251231.htm",
                "synp-8k.htm",
                "nt10q.htm",
                "synp-20250930.htm",
            ],
            "primaryDocDescription": ["10-K", "8-K", "", "10-Q"],
        },
        "files": [
            {
                "name": "CIK0009999901-submissions-001.json",
                "filingCount": 1042,
                "filingFrom": "2019-04-01",
                "filingTo": "2022-06-30",
            }
        ],
    },
}

# The shape of https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json (cik is an integer).
COMPANY_FACTS: dict[str, Any] = {
    "cik": 9999901,
    "entityName": "Synthetic Polymers Inc.",
    "facts": {
        "dei": {
            "EntityCommonStockSharesOutstanding": {
                "label": "Entity Common Stock, Shares Outstanding",
                "description": "Indicate number of shares outstanding.",
                "units": {
                    "shares": [
                        {
                            "end": "2026-01-31",
                            "val": 702000000,
                            "accn": "0009999901-26-000012",
                            "fy": 2025,
                            "fp": "FY",
                            "form": "10-K",
                            "filed": "2026-02-05",
                            "frame": "CY2025Q4I",
                        }
                    ]
                },
            }
        },
        "us-gaap": {
            "Revenues": {
                "label": "Revenues",
                "description": "Amount of revenue recognized.",
                "units": {
                    "USD": [
                        {
                            "start": "2024-01-01",
                            "end": "2024-12-31",
                            "val": 42964000000,
                            "accn": "0009999901-26-000012",
                            "fy": 2025,
                            "fp": "FY",
                            "form": "10-K",
                            "filed": "2026-02-05",
                        },
                        {
                            "start": "2025-01-01",
                            "end": "2025-12-31",
                            "val": 44622000000,
                            "accn": "0009999901-26-000012",
                            "fy": 2025,
                            "fp": "FY",
                            "form": "10-K",
                            "filed": "2026-02-05",
                            "frame": "CY2025",
                        },
                    ]
                },
            },
            "EarningsPerShareBasic": {
                "label": "Earnings Per Share, Basic",
                "description": None,
                "units": {
                    "USD/shares": [
                        {
                            "start": "2025-01-01",
                            "end": "2025-12-31",
                            "val": 1.57,
                            "accn": "0009999901-26-000012",
                            "fy": None,
                            "fp": None,
                            "form": "10-K",
                            "filed": "2026-02-05",
                        }
                    ]
                },
            },
        },
    },
}


def _submissions(**recent_overrides: Any) -> dict[str, Any]:
    doc = copy.deepcopy(SUBMISSIONS)
    doc["filings"]["recent"].update(recent_overrides)
    return doc


# --- submissions -------------------------------------------------------------------------------


def test_submissions_doc_parses_the_real_field_names() -> None:
    doc = SubmissionsDoc.model_validate(SUBMISSIONS)
    assert doc.cik == "0009999901"
    assert doc.name == "Synthetic Polymers Inc."
    assert (doc.entityType, doc.sic, doc.category, doc.fiscalYearEnd) == (
        "operating",
        "2821",
        "Large accelerated filer",
        "1231",
    )
    assert doc.tickers == ["SYNP"] and doc.exchanges == ["NYSE"]
    assert doc.stateOfIncorporation == "DE"
    assert doc.addresses is not None and doc.addresses.business is not None
    assert doc.addresses.business.stateOrCountry == "MI"
    assert doc.addresses.business.isForeignLocation == 0
    former = doc.formerNames[0]
    assert (former.name, former.from_, former.to) == (
        "Synthetic Holdings Inc.",
        "2018-08-24T00:00:00.000Z",
        "2019-04-01T00:00:00.000Z",
    )
    assert former.model_dump(by_alias=True)["from"] == "2018-08-24T00:00:00.000Z"
    assert len(doc.filings.recent) == 4
    assert doc.filings.recent.accessionNumber[2] == "0001193125-25-270001"
    page = doc.filings.files[0]
    assert (page.name, page.filingCount) == ("CIK0009999901-submissions-001.json", 1042)
    assert (page.filingFrom, page.filingTo) == (date(2019, 4, 1), date(2022, 6, 30))


def test_submissions_doc_tolerates_unknown_fields_at_every_level() -> None:
    raw = copy.deepcopy(SUBMISSIONS)
    raw["newTopLevelField"] = {"added": "by SEC"}
    raw["addresses"]["business"]["newAddressField"] = "x"
    raw["filings"]["newFilingsField"] = 1
    raw["filings"]["recent"]["newParallelArray"] = ["a", "b", "c", "d"]
    raw["filings"]["files"][0]["newFileField"] = True
    raw["formerNames"][0]["newNameField"] = None
    doc = SubmissionsDoc.model_validate(raw)
    assert doc.model_extra is not None
    assert doc.model_extra["newTopLevelField"] == {"added": "by SEC"}
    assert doc.model_extra["ownerOrg"] == "08 Industrial Applications and Services"
    assert doc.filings.recent.model_extra is not None
    assert doc.filings.recent.model_extra["core_type"][0] == "10-K"
    assert SubmissionsDoc.model_validate_json(json.dumps(raw)).cik == "0009999901"


@pytest.mark.parametrize("cik", ["9999901", 9999901, "0009999901"])
def test_submissions_cik_is_normalized_to_cik10(cik: str | int) -> None:
    assert SubmissionsDoc.model_validate({**SUBMISSIONS, "cik": cik}).cik == "0009999901"


@pytest.mark.parametrize("cik", ["", "0", "12345678901", "abc", None, True])
def test_submissions_reject_an_invalid_cik(cik: object) -> None:
    with pytest.raises(ValidationError):
        SubmissionsDoc.model_validate({**SUBMISSIONS, "cik": cik})


@pytest.mark.parametrize("missing", ["cik", "name", "filings"])
def test_submissions_required_top_level_fields(missing: str) -> None:
    raw = {key: value for key, value in SUBMISSIONS.items() if key != missing}
    with pytest.raises(ValidationError):
        SubmissionsDoc.model_validate(raw)


@pytest.mark.parametrize(
    "missing", ["accessionNumber", "filingDate", "reportDate", "form", "items", "primaryDocument"]
)
def test_a_missing_required_parallel_array_fails_loudly(missing: str) -> None:
    raw = copy.deepcopy(SUBMISSIONS)
    del raw["filings"]["recent"][missing]
    with pytest.raises(ValidationError):
        SubmissionsDoc.model_validate(raw)


def test_optional_fields_may_be_absent_or_blank() -> None:
    raw = {"cik": "9999901", "name": "Minimal Co", "filings": {"recent": _empty_recent()}}
    doc = SubmissionsDoc.model_validate(raw)
    assert doc.sic is None and doc.addresses is None
    assert doc.tickers == [] and doc.exchanges == [] and doc.formerNames == []
    assert doc.filings.files == []
    assert list(doc.filings.recent.rows()) == []
    blank = SubmissionsDoc.model_validate({**SUBMISSIONS, "sic": "", "category": " "})
    assert blank.sic is None and blank.category is None


def _empty_recent() -> dict[str, list[Any]]:
    return {
        name: []
        for name in (
            "accessionNumber",
            "filingDate",
            "reportDate",
            "form",
            "items",
            "primaryDocument",
        )
    }


def test_rows_yield_one_typed_row_per_filing() -> None:
    rows = list(SubmissionsDoc.model_validate(SUBMISSIONS).filings.recent.rows())
    assert len(rows) == 4
    assert all(isinstance(row, SubmissionsFilingRow) for row in rows)

    annual, current, notice, quarterly = rows
    assert annual == SubmissionsFilingRow(
        accession_number="0009999901-26-000012",
        filing_date=date(2026, 2, 5),
        report_date=date(2025, 12, 31),
        acceptance_datetime_raw="2026-02-05T16:31:12.000Z",
        act="34",
        form="10-K",
        file_number="001-99999",
        film_number="26500001",
        items=[],
        sec_reported_size=18765432,
        is_xbrl=True,
        is_inline_xbrl=True,
        primary_document="synp-20251231.htm",
        primary_doc_description="10-K",
    )
    assert current.items == ["2.02", "9.01"]
    # Conventions §4: an empty reportDate is NULL; other empty strings are None as well.
    assert notice.report_date is None
    assert notice.film_number is None
    assert notice.primary_doc_description is None
    assert (notice.is_xbrl, notice.is_inline_xbrl) == (False, False)
    assert notice.form == "NT 10-Q"
    assert quarterly.report_date == date(2025, 9, 30)


def test_rows_tolerate_absent_optional_arrays() -> None:
    recent = SubmissionsRecent.model_validate(
        {
            "accessionNumber": ["0009999901-26-000012"],
            "filingDate": ["2026-02-05"],
            "reportDate": [None],
            "form": ["10-K"],
            "items": [None],
            "primaryDocument": [""],
        }
    )
    (row,) = recent.rows()
    assert row.report_date is None and row.items == [] and row.primary_document is None
    assert row.sec_reported_size is None and row.is_xbrl is None and row.act is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"form": ["10-K", "8-K", "NT 10-Q"]},  # a required array is short
        {"reportDate": ["2025-12-31"] * 5},  # a required array is long
        {"size": [1, 2]},  # an optional array is short
        {"isInlineXBRL": []},
    ],
)
def test_unequal_parallel_arrays_are_rejected_at_parse_time(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="unequal lengths") as excinfo:
        SubmissionsDoc.model_validate(_submissions(**overrides))
    assert isinstance(excinfo.value, ValidationError)
    with pytest.raises(ValueError, match="unequal lengths"):
        SubmissionsPage.model_validate(_submissions(**overrides)["filings"]["recent"])


def test_rows_recheck_alignment_because_the_mirror_models_are_mutable() -> None:
    recent = SubmissionsDoc.model_validate(SUBMISSIONS).filings.recent
    recent.form.pop()
    with pytest.raises(ValueError, match=r"unequal lengths: .*form=3"):
        recent.rows()  # raises before the first row is requested


def test_a_malformed_row_is_a_value_error() -> None:
    bad_accession = SubmissionsDoc.model_validate(
        _submissions(accessionNumber=["not-an-accession", "x", "y", "z"])
    )
    with pytest.raises(ValueError):
        list(bad_accession.filings.recent.rows())
    bad_date = SubmissionsDoc.model_validate(
        _submissions(filingDate=["05/02/2026", "2026-01-29", "2025-11-10", "2025-10-24"])
    )
    with pytest.raises(ValueError):
        list(bad_date.filings.recent.rows())


def test_submissions_page_has_the_parallel_arrays_at_top_level() -> None:
    page = SubmissionsPage.model_validate(SUBMISSIONS["filings"]["recent"])
    assert isinstance(page, SubmissionsRecent)
    assert [row.form for row in page.rows()] == ["10-K", "8-K", "NT 10-Q", "10-Q"]


# --- XBRL APIs ---------------------------------------------------------------------------------


def test_company_facts_doc_parses_and_normalizes_the_integer_cik() -> None:
    doc = CompanyFactsDoc.model_validate(COMPANY_FACTS)
    assert doc.cik == "0009999901"  # integer in the document, cik10 in the model
    assert doc.entityName == "Synthetic Polymers Inc."
    assert set(doc.facts) == {"dei", "us-gaap"}
    revenue = doc.facts["us-gaap"]["Revenues"]
    assert revenue.label == "Revenues"
    prior, current = revenue.units["USD"]
    assert (prior.start, prior.end) == (date(2024, 1, 1), date(2024, 12, 31))
    assert prior.frame is None and current.frame == "CY2025"
    assert current.val == Decimal(44622000000) and isinstance(current.val, Decimal)
    assert (current.accn, current.fy, current.fp, current.form, current.filed) == (
        "0009999901-26-000012",
        2025,
        "FY",
        "10-K",
        date(2026, 2, 5),
    )
    shares = doc.facts["dei"]["EntityCommonStockSharesOutstanding"].units["shares"][0]
    assert shares.start is None  # an instant has no start
    eps = doc.facts["us-gaap"]["EarningsPerShareBasic"].units["USD/shares"][0]
    assert eps.fy is None and eps.fp is None


def test_company_facts_values_stay_exact_when_parsed_with_parse_float_decimal() -> None:
    text = json.dumps(COMPANY_FACTS).replace("1.57", "1.5700000000000000001")
    doc = CompanyFactsDoc.model_validate(json.loads(text, parse_float=Decimal))
    eps = doc.facts["us-gaap"]["EarningsPerShareBasic"].units["USD/shares"][0]
    assert eps.val == Decimal("1.5700000000000000001")
    assert CompanyFactsDoc.model_validate(COMPANY_FACTS).facts["us-gaap"][
        "EarningsPerShareBasic"
    ].units["USD/shares"][0].val == Decimal("1.57")


def test_company_facts_tolerate_unknown_fields_and_require_the_essential_ones() -> None:
    raw = copy.deepcopy(COMPANY_FACTS)
    raw["newField"] = 1
    raw["facts"]["us-gaap"]["Revenues"]["newConceptField"] = "x"
    raw["facts"]["us-gaap"]["Revenues"]["units"]["USD"][0]["newItemField"] = "y"
    doc = CompanyFactsDoc.model_validate(raw)
    assert doc.facts["us-gaap"]["Revenues"].units["USD"][0].model_extra == {"newItemField": "y"}

    with pytest.raises(ValidationError):
        CompanyFactsDoc.model_validate({"cik": 9999901, "entityName": "No facts"})
    for required in ("end", "val", "accn", "form", "filed"):
        broken = copy.deepcopy(COMPANY_FACTS)
        del broken["facts"]["us-gaap"]["Revenues"]["units"]["USD"][0][required]
        with pytest.raises(ValidationError):
            CompanyFactsDoc.model_validate(broken)


def test_company_concept_doc() -> None:
    concept = COMPANY_FACTS["facts"]["us-gaap"]["Revenues"]
    doc = CompanyConceptDoc.model_validate(
        {
            "cik": 9999901,
            "taxonomy": "us-gaap",
            "tag": "Revenues",
            "label": concept["label"],
            "description": concept["description"],
            "entityName": "Synthetic Polymers Inc.",
            "units": concept["units"],
            "somethingNew": True,
        }
    )
    assert (doc.cik, doc.taxonomy, doc.tag) == ("0009999901", "us-gaap", "Revenues")
    assert len(doc.units["USD"]) == 2
    with pytest.raises(ValidationError):
        CompanyConceptDoc.model_validate({"cik": 9999901, "taxonomy": "us-gaap", "tag": "X"})


def test_filing_directory_index_uses_the_hyphenated_edgar_keys() -> None:
    raw = {
        "directory": {
            "name": "/Archives/edgar/data/9999901/000999990126000012",
            "parent-dir": "/Archives/edgar/data/9999901",
            "item": [
                {
                    "last-modified": "2026-02-05 16:31:12",
                    "name": "0009999901-26-000012-index-headers.html",
                    "type": "text.gif",
                    "size": "",
                },
                {
                    "last-modified": "2026-02-05 16:31:12",
                    "name": "synp-20251231.htm",
                    "type": "text.gif",
                    "size": "18765432",
                    "extra": 1,
                },
            ],
        }
    }
    index = FilingDirectoryIndex.model_validate(raw)
    assert index.directory.parent_dir == "/Archives/edgar/data/9999901"
    first, second = index.directory.item
    assert first.last_modified == "2026-02-05 16:31:12" and first.size is None
    assert (second.name, second.size) == ("synp-20251231.htm", "18765432")
    assert index.model_dump(by_alias=True)["directory"]["parent-dir"].endswith("/9999901")
    with pytest.raises(ValidationError):
        FilingDirectoryIndex.model_validate({"directory": {"name": "x"}})


# --- CII shapes --------------------------------------------------------------------------------


def _download(**overrides: Any) -> SecDownload:
    values: dict[str, Any] = {
        "url": "https://data.sec.gov/submissions/CIK0009999901.json",
        "http_status": 200,
        "retrieved_at": datetime(2026, 11, 25, 9, 0, tzinfo=UTC),
        "etag": '"abc"',
        "last_modified": "Wed, 25 Nov 2026 08:00:00 GMT",
        "content_type": "application/json",
        "byte_size": 1234,
        "sha256": SHA,
        "staging_path": "/var/tmp/cii/staging/submissions.json",
    }
    values.update(overrides)
    return SecDownload(**values)


def test_sec_download_has_a_path_and_an_aware_timestamp() -> None:
    download = _download()
    assert download.staging_path == Path("/var/tmp/cii/staging/submissions.json")
    assert isinstance(download.staging_path, Path)
    assert download.retrieved_at.tzinfo is not None
    for overrides in (
        {"retrieved_at": datetime(2026, 11, 25, 9, 0)},  # naive
        {"url": "https://example.com/submissions.json"},
        {"sha256": SHA.upper()},
        {"byte_size": -1},
        {"unexpected": 1},
    ):
        with pytest.raises(ValidationError):
            _download(**overrides)


def test_sec_json_and_sec_parsed_are_generic_over_the_parsed_document() -> None:
    wrapped = SecJson[SubmissionsDoc](
        download=_download(), from_cache=False, snapshot_artifact_id=None, parsed=SUBMISSIONS
    )
    assert isinstance(wrapped.parsed, SubmissionsDoc)
    assert wrapped.parsed.cik == "0009999901"
    registered = wrapped.model_copy(update={"snapshot_artifact_id": UUID(int=7)})
    assert registered.snapshot_artifact_id == UUID(int=7)
    with pytest.raises(ValidationError):
        SecJson[CompanyFactsDoc](
            download=_download(), from_cache=True, snapshot_artifact_id=None, parsed=SUBMISSIONS
        )
    with pytest.raises(ValidationError):
        wrapped.from_cache = True  # type: ignore[misc]  # frozen ContractModel

    header = _header()
    parsed = SecParsed[FilingDocumentList](download=_download(), parsed=header)
    assert parsed.parsed.filers[0].cik == "0009999901"


def _header(**overrides: Any) -> FilingDocumentList:
    values: dict[str, Any] = {
        "accession_number": "0009999901-26-000012",
        "submission_type": "10-K",
        "period_of_report": date(2025, 12, 31),
        "filed_as_of_date": date(2026, 2, 5),
        "date_as_of_change": None,
        "filers": [
            HeaderFiler(
                ordinal=1,
                cik="0009999901",
                conformed_name="Synthetic Polymers Inc.",
                sic="2821",
                state_of_incorporation="DE",
                fiscal_year_end_mmdd="1231",
                form_type="10-K",
                file_number="001-99999",
                film_number="26500001",
            )
        ],
        "item_information": [],
        "documents": [
            FilingDocument(
                sequence=1,
                sec_document_type="10-K",
                file_name="synp-20251231.htm",
                description="10-K",
            )
        ],
    }
    values.update(overrides)
    return FilingDocumentList(**values)


def test_filing_document_list_is_a_strict_contract_model() -> None:
    header = _header()
    assert header.documents[0].file_name == "synp-20251231.htm"
    with pytest.raises(ValidationError):
        _header(filers=[])  # at least one FILER section
    with pytest.raises(ValidationError):
        _header(unexpected=True)  # CII's own parse: extra fields are forbidden
    with pytest.raises(ValidationError):
        FilingDocument(
            sequence=1, sec_document_type="10-K", file_name="../etc/passwd", description=None
        )
    with pytest.raises(ValidationError):
        HeaderFiler(
            ordinal=0,
            cik="0009999901",
            conformed_name="x",
            sic=None,
            state_of_incorporation=None,
            fiscal_year_end_mmdd=None,
            form_type=None,
            file_number=None,
            film_number=None,
        )
