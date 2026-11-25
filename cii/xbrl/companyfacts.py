"""Company Facts projection (H §10.1-§10.3).

Guarantees:

* every unit and every item of every projected ``taxonomy:tag`` becomes one ``FinancialFact``
  (``period_type = duration`` when the item has ``start``, else ``instant``; ``dimensions = {}``;
  ``source_kind = companyfacts``; ``source_artifact_id`` = the snapshot artifact);
* ``fact_id`` comes from ``cii.contracts.ids.fact_id_for`` and equals the natural key;
* values are ``Decimal`` only. ``parse_companyfacts_json`` parses JSON numbers from their text
  (``parse_float=Decimal``), so no value ever passes through a binary float;
* ``filing_id`` is resolved through the filing registry when the accession is registered.

It does not call SEC, does not compute metrics and never invents a value: items whose accession or
period cannot be stored (malformed accession, end before start) are skipped, not repaired.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import ValidationError

from cii.contracts.enums import ErrorCode, FactSourceKind, FactStatus, PeriodType
from cii.contracts.errors import FactsError
from cii.contracts.facts import ConceptProjection, FinancialFact
from cii.contracts.ids import ACCESSION_RE, dims_hash, fact_id_for
from cii.contracts.sec_payloads import CompanyFactItem, CompanyFactsDoc
from cii.xbrl.models import EXTRACTION_VERSION, STANDARD_TAXONOMIES

EMPTY_DIMS_HASH = dims_hash({})

FilingResolver = Callable[[str], UUID | None]


def parse_companyfacts_json(raw: bytes | str) -> CompanyFactsDoc:
    """Parse a Company Facts document with every JSON number read from its text as ``Decimal``."""
    doc: CompanyFactsDoc | None = None
    try:
        data: Any = json.loads(raw, parse_float=Decimal)
        doc = CompanyFactsDoc.model_validate(data)
    except (ValueError, ValidationError):
        doc = None
    if doc is None:
        raise FactsError(
            ErrorCode.SEC_SCHEMA_MISMATCH,
            retryable=False,
            user_message="The SEC company facts document could not be read.",
        )
    return doc


def _exact_decimal(value: Any) -> Decimal:
    # A float can only reach here if a caller bypassed ``parse_companyfacts_json``; its shortest
    # repr is the closest text we can recover. Integers and Decimals are exact.
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        return Decimal(repr(value))
    return Decimal(value)


def iter_projected_items(
    doc: CompanyFactsDoc, projection: ConceptProjection
) -> Iterator[tuple[str, str, str, CompanyFactItem]]:
    """``(taxonomy, tag, unit, item)`` for every projected concept present in ``doc``."""
    for taxonomy in sorted(projection.tags):
        concepts = doc.facts.get(taxonomy, {})
        for tag in projection.tags[taxonomy]:
            concept = concepts.get(tag)
            if concept is None:
                continue
            for unit in sorted(concept.units):
                for item in concept.units[unit]:
                    yield taxonomy, tag, unit, item


def project_companyfacts(
    issuer_id: UUID,
    doc: CompanyFactsDoc,
    projection: ConceptProjection,
    *,
    source_artifact_id: UUID,
    resolve_filing: FilingResolver,
    extraction_version: str = EXTRACTION_VERSION,
) -> list[FinancialFact]:
    """H §10.3: one ``FinancialFact`` per projected item (status ``active``)."""
    facts: list[FinancialFact] = []
    filing_ids: dict[str, UUID | None] = {}
    for taxonomy, tag, unit, item in iter_projected_items(doc, projection):
        if not ACCESSION_RE.fullmatch(item.accn):
            continue
        if item.start is not None and item.end < item.start:
            continue
        if item.accn not in filing_ids:
            filing_ids[item.accn] = resolve_filing(item.accn)
        period_type = PeriodType.duration if item.start is not None else PeriodType.instant
        facts.append(
            FinancialFact(
                fact_id=fact_id_for(
                    doc.cik, taxonomy, tag, unit, item.start, item.end, item.accn, EMPTY_DIMS_HASH
                ),
                issuer_id=issuer_id,
                cik=doc.cik,
                taxonomy=taxonomy,
                tag=tag,
                is_custom_taxonomy=taxonomy not in STANDARD_TAXONOMIES,
                unit=unit,
                value_numeric=_exact_decimal(item.val),
                decimals=None,
                period_type=period_type,
                period_start=item.start,
                period_end=item.end,
                duration_days=(
                    (item.end - item.start).days + 1 if item.start is not None else None
                ),
                reported_fiscal_year=item.fy,
                reported_fiscal_period=item.fp,
                form=item.form,
                filed_date=item.filed,
                accession_number=item.accn,
                filing_id=filing_ids[item.accn],
                frame=item.frame,
                dimensions={},
                dims_hash=EMPTY_DIMS_HASH,
                source_kind=FactSourceKind.companyfacts,
                source_artifact_id=source_artifact_id,
                extraction_version=extraction_version,
                status=FactStatus.active,
            )
        )
    return facts


__all__ = [
    "EMPTY_DIMS_HASH",
    "FilingResolver",
    "iter_projected_items",
    "parse_companyfacts_json",
    "project_companyfacts",
]
