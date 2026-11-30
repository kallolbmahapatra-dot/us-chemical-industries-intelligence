"""Builders of valid contract objects for the contract tests. Synthetic data only.

Every builder returns the keyword arguments of a valid object, so a test can override one
field to produce exactly one violation.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from cii.contracts.calc import CalculationResult
from cii.contracts.documents import Locator
from cii.contracts.facts import FinancialFact
from cii.contracts.filing import FilingRef
from cii.contracts.ids import (
    dims_hash,
    fact_id_for,
    filing_id_for,
    issuer_id_for,
)
from cii.contracts.issuer import IssuerRef

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
SHA = "ab" + "0" * 62
SHA2 = "cd" + "1" * 62

CIK_A = "0000029915"
CIK_B = "0001751788"
AGENT_CIK = "0001193125"  # a filing agent: the accession prefix, never the archive CIK
ACCESSION = "0001193125-26-352325"
DIRECTORY = "https://www.sec.gov/Archives/edgar/data/29915/000119312526352325/"
DOC_URL = DIRECTORY + "dow-20251231.htm"
INDEX_URL = DIRECTORY + "0001193125-26-352325-index.html"

U1 = UUID(int=1)
U2 = UUID(int=2)
U3 = UUID(int=3)
U4 = UUID(int=4)


def issuer_ref(cik: str = CIK_A, name: str = "Synthetic Chemical Co") -> IssuerRef:
    return IssuerRef(issuer_id=issuer_id_for(cik), cik=cik, name=name)


def filing_ref(**overrides: Any) -> FilingRef:
    values: dict[str, Any] = {
        "filing_id": filing_id_for(ACCESSION),
        "accession_number": ACCESSION,
        "form": "10-K",
        "filing_date": date(2026, 2, 5),
        "report_date": date(2025, 12, 31),
        "archive_cik": CIK_A,
        "sec_primary_document_url": DOC_URL,
        "sec_filing_index_url": INDEX_URL,
    }
    values.update(overrides)
    return FilingRef(**values)


def fact_kwargs(**overrides: Any) -> dict[str, Any]:
    empty = dims_hash()
    values: dict[str, Any] = {
        "fact_id": fact_id_for(
            CIK_A,
            "us-gaap",
            "Revenues",
            "USD",
            date(2025, 1, 1),
            date(2025, 12, 31),
            ACCESSION,
            empty,
        ),
        "issuer_id": issuer_id_for(CIK_A),
        "cik": CIK_A,
        "taxonomy": "us-gaap",
        "tag": "Revenues",
        "is_custom_taxonomy": False,
        "unit": "USD",
        "value_numeric": Decimal(42964000000),
        "decimals": None,
        "period_type": "duration",
        "period_start": date(2025, 1, 1),
        "period_end": date(2025, 12, 31),
        "duration_days": 365,
        "reported_fiscal_year": 2025,
        "reported_fiscal_period": "FY",
        "form": "10-K",
        "filed_date": date(2026, 2, 5),
        "accession_number": ACCESSION,
        "filing_id": filing_id_for(ACCESSION),
        "frame": "CY2025",
        "dimensions": {},
        "dims_hash": empty,
        "source_kind": "companyfacts",
        "source_artifact_id": U1,
        "extraction_version": "companyfacts@1.0.0",
        "status": "active",
    }
    values.update(overrides)
    return values


def fact(**overrides: Any) -> FinancialFact:
    return FinancialFact(**fact_kwargs(**overrides))


def trace_kwargs(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "metric_id": "operating_margin_fy",
        "formula_version": "1",
        "definition_hash": SHA,
        "engine_version": "cii.finance.engine/1",
        "period_label": "FY2025",
        "period_start": date(2025, 1, 1),
        "period_end": date(2025, 12, 31),
        "selection_policy": "latest_annual_report_basis",
        "inputs": [],
        "steps": [],
        "raw_value": Decimal("0.0731"),
        "rounding": {"display": "percent", "decimals": 1, "mode": "ROUND_HALF_UP"},
        "display_value": "7.3%",
        "warnings": [],
        "computed_at": NOW,
    }
    values.update(overrides)
    return values


def calc_kwargs(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "calc_id": U2,
        "calc_key": SHA2,
        "metric_id": "operating_margin_fy",
        "issuer_id": issuer_id_for(CIK_A),
        "period_basis": "FY",
        "period_label": "FY2025",
        "value": Decimal("0.0731"),
        "unit": "ratio",
        "status": "ok",
        "warnings": [],
        "trace": trace_kwargs(),
        "citations": [filing_ref()],
    }
    values.update(overrides)
    return values


def calculation(**overrides: Any) -> CalculationResult:
    return CalculationResult(**calc_kwargs(**overrides))


def locator(**overrides: Any) -> Locator:
    values: dict[str, Any] = {
        "section_code": "10K.ITEM_1A",
        "section_title": "Risk Factors",
        "heading_path": ["Part I", "Item 1A. Risk Factors"],
        "anchor_id": "item1a",
        "page_hint": None,
        "table_index": None,
        "char_start": 120,
        "char_end": 980,
    }
    values.update(overrides)
    return Locator(**values)


def retrieved_chunk_kwargs(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "chunk_id": U3,
        "point_id": U3,
        "index_id": "c2_v1_e1",
        "text": "Feedstock costs may fluctuate.",
        "text_sha256": SHA,
        "issuer": issuer_ref(),
        "filing": filing_ref(),
        "form_family": "10-K",
        "report_period_end": date(2025, 12, 31),
        "fiscal_year": 2025,
        "section_code": "10K.ITEM_1A",
        "section_title": "Risk Factors",
        "content_type": "narrative",
        "locator": locator(),
        "scores": {
            "dense_rank": 1,
            "dense_score": 0.82,
            "lexical_rank": 3,
            "lexical_score": 11.4,
            "rrf_score": 0.032,
            "final_rank": 1,
        },
        "injection_risk": "none",
    }
    values.update(overrides)
    return values


def citation_kwargs(**overrides: Any) -> dict[str, Any]:
    """A valid chunk citation."""
    values: dict[str, Any] = {
        "citation_no": 1,
        "evidence_label": "E1",
        "kind": "chunk",
        "issuer": issuer_ref(),
        "accession_number": ACCESSION,
        "form": "10-K",
        "filing_date": date(2026, 2, 5),
        "report_period_end": date(2025, 12, 31),
        "section_code": "10K.ITEM_1A",
        "section_title": "Risk Factors",
        "sec_document_url": DOC_URL,
        "sec_filing_index_url": INDEX_URL,
        "anchor_id": "item1a",
        "page_hint": None,
        "quote_excerpt": "Feedstock costs may fluctuate.",
        "chunk_id": U3,
        "fact_id": None,
        "calc_id": None,
        "validation": {"status": "valid", "checks": {"V1": True}, "errors": []},
    }
    values.update(overrides)
    return values


def payload_kwargs(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "chunk_id": U3,
        "filing_id": filing_id_for(ACCESSION),
        "normalized_artifact_id": U4,
        "issuer_ids": [issuer_id_for(CIK_A)],
        "ciks": [CIK_A],
        "archive_cik": CIK_A,
        "accession_number": ACCESSION,
        "form": "10-K",
        "form_family": "10-K",
        "is_amendment": False,
        "filing_date_int": 20260205,
        "report_period_end_int": 20251231,
        "fiscal_year": 2025,
        "section_code": "10K.ITEM_1A",
        "content_type": "narrative",
        "chunker_id": "c2_section_recursive_v1",
        "locator": locator(),
        "text": "Feedstock costs may fluctuate.",
        "text_sha256": SHA,
        "lexical_text": "Risk Factors. Feedstock costs may fluctuate.",
        "embed_text_sha256": SHA2,
        "sec_document_url": DOC_URL,
        "sec_filing_index_url": INDEX_URL,
        "doc_status": "active",
    }
    values.update(overrides)
    return values
