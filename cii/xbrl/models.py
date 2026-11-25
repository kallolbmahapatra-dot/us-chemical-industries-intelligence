"""Module-local models of ``cii.xbrl`` (H §10; G §5.5).

``FactsConsistency`` crosses the module boundary (``FactService.consistency``, used by the
catalogue availability rules) and is therefore a **contract candidate**: it is re-exported by
``cii.xbrl.api`` until the owner of ``cii.contracts`` adopts it. ``StoredFact`` is internal to
this module's repositories.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic import Field

from cii.contracts.base import ContractModel
from cii.contracts.enums import ConsistencyStatus
from cii.contracts.facts import FinancialFact

EXTRACTION_VERSION = "companyfacts_projection@1.0.0"
STANDARD_TAXONOMIES = frozenset({"us-gaap", "ifrs-full", "dei", "srt"})  # H §10.2 limitation 1

# Per-group classification used by ``FactsConsistency.details``.
GROUP_ALIGNED = "aligned"
GROUP_LAGGING = "prior_fiscal_year_only"
GROUP_NON_ANNUAL = "non_annual_durations_only"
GROUP_NON_USD = "non_usd_only"
GROUP_MISSING = "missing"


class FactsConsistency(ContractModel):
    """Period and unit consistency of the required groups (G §5.5). CONTRACT CANDIDATE.

    ``details`` maps each required group to one of ``aligned``, ``prior_fiscal_year_only``,
    ``non_annual_durations_only``, ``non_usd_only`` or ``missing``.
    """

    period_status: ConsistencyStatus
    unit_status: ConsistencyStatus
    details: dict[str, str] = Field(default_factory=dict)


@dataclass(frozen=True)
class StoredFact:
    """A ``financial_fact`` row: the contract fields plus the bookkeeping columns."""

    fact: FinancialFact
    first_source_artifact_id: UUID
    first_seen_at: datetime
    last_seen_at: datetime


@dataclass(frozen=True)
class UpsertCounts:
    inserted: int
    refreshed: int
    conflicted: int


__all__ = [
    "EXTRACTION_VERSION",
    "GROUP_ALIGNED",
    "GROUP_LAGGING",
    "GROUP_MISSING",
    "GROUP_NON_ANNUAL",
    "GROUP_NON_USD",
    "STANDARD_TAXONOMIES",
    "FactsConsistency",
    "StoredFact",
    "UpsertCounts",
]
