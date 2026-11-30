"""User-facing warning and status texts (J §6). Pure data plus a formatting helper.

``WARNING_TEXTS`` is copied from ``J_UI_INFORMATION_ARCHITECTURE.md`` §6 (``TAG_SWITCH`` and
``CONCEPT_VARIANT_USED`` share one row there). ``AVAILABILITY_REASON_TEXTS`` implements the last
row of J §6 ("one sentence each, generated from the reason code") for places that have only the
reason code, such as a catalogue row; the run-specific templates with placeholders are
``failure_reason_codes`` in ``specs/availability_rules.v1.1.yaml`` and belong to the availability
rules configuration, not to this module.
"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from cii.contracts.base import JsonScalar
from cii.contracts.data_warning import DataWarning
from cii.contracts.enums import AvailabilityReason, WarningCode

WARNING_TEXTS: dict[WarningCode, str] = {
    WarningCode.STALE_AVAILABILITY: (
        "Availability was last confirmed more than 48 hours ago; recent filings may be missing."
    ),
    WarningCode.OVERDUE_FILING: (
        "A periodic report expected by {due_date} has not been found on EDGAR."
    ),
    WarningCode.PARTIAL_TIER: (
        "Partial data (Tier B): some forms, periods or financial concepts are missing; affected "
        "calculations are disabled."
    ),
    WarningCode.FACTS_MISSING: (
        "Reported XBRL values needed for this metric are not available for the requested period."
    ),
    WarningCode.AMENDMENT_EVIDENCE: "Part of this answer relies on an amended filing ({form}).",
    WarningCode.RECAST_VALUES: (
        "The issuer reported different values for this period in later filings; the value shown "
        "follows the {policy} basis."
    ),
    WarningCode.NON_ALIGNED_FISCAL_PERIODS: (
        "Fiscal years end on different dates ({dates}); comparison is approximate."
    ),
    WarningCode.NON_USD_UNITS: (
        "Values are not reported in USD; no currency conversion is performed."
    ),
    WarningCode.PARSE_LOW_CONFIDENCE: (
        "Section boundaries in this filing were detected with low confidence."
    ),
    WarningCode.NOT_INDEXED: "Filings for this issuer are not yet indexed for research.",
    WarningCode.FOREIGN_DOMICILE: (
        "Incorporated outside the US ({jurisdiction}); listed on a US exchange."
    ),
    WarningCode.TAG_SWITCH: (
        "The issuer used a different XBRL element for this concept ({tag}); see the trace."
    ),
    WarningCode.CONCEPT_VARIANT_USED: (
        "The issuer used a different XBRL element for this concept ({tag}); see the trace."
    ),
    WarningCode.NEGATIVE_DENOMINATOR: (
        "The ratio is not meaningful because the denominator is negative."
    ),
    WarningCode.DEBT_COMPONENTS_PARTIAL: (
        "Some debt components are not reported separately; total debt may be understated."
    ),
    WarningCode.CALCULATED_NOT_ADJUSTED: (
        "Calculated from reported line items; this is not the issuer's adjusted (non-GAAP) figure."
    ),
    WarningCode.GROSS_PROFIT_MISMATCH: (
        "Revenue minus cost of revenue differs from the reported gross profit by more than 0.5 %; "
        "both values are shown in the trace."
    ),
    WarningCode.INCORPORATED_BY_REFERENCE: (
        "This section is incorporated by reference from another document."
    ),
    WarningCode.EVIDENCE_BROADENED: "Search filters were widened to find enough evidence.",
    WarningCode.REQUIRES_FILING_LEVEL_XBRL: (
        "This requires segment or company-specific XBRL data, which is not enabled yet."
    ),
}

AVAILABILITY_REASON_TEXTS: dict[AvailabilityReason, str] = {
    AvailabilityReason.NO_PERIODIC_IN_WINDOW: "No 10-K or 10-Q was filed in the last 365 days.",
    AvailabilityReason.ANNUAL_OVERDUE: (
        "The expected annual report has not been found on EDGAR after its due date."
    ),
    AvailabilityReason.QUARTERLY_OVERDUE: (
        "The expected quarterly report has not been found on EDGAR after its due date."
    ),
    AvailabilityReason.NT_FILED_PENDING: (
        "A late-filing notice was filed; the extension period is still open."
    ),
    AvailabilityReason.NT_EXTENSION_NOT_APPLIED: (
        "A late-filing notice was filed, but CII's evidence classification did not apply an "
        "extension."
    ),
    AvailabilityReason.NT_PARTIAL_REPRESENTATION: (
        "The late-filing notice did not clearly make both required representations."
    ),
    AvailabilityReason.SUBMISSIONS_FETCH_FAILED: (
        "The latest SEC submissions data could not be retrieved."
    ),
    AvailabilityReason.PRIMARY_DOWNLOAD_FAILED: (
        "The primary document of a recent filing could not be downloaded."
    ),
    AvailabilityReason.PARSE_SMOKE_FAILED: (
        "A recent filing could not be parsed into sections, so it is not indexed for research."
    ),
    AvailabilityReason.COMPANYFACTS_NOT_FOUND: (
        "SEC Company Facts (XBRL) data was not found for this issuer."
    ),
    AvailabilityReason.COMPANYFACTS_ERROR: (
        "SEC Company Facts (XBRL) data could not be loaded in the last check."
    ),
    AvailabilityReason.CORE_CONCEPT_MISSING: (
        "One or more required financial concepts are not reported."
    ),
    AvailabilityReason.PERIOD_INCONSISTENT: (
        "Reported periods are inconsistent across recent filings."
    ),
    AvailabilityReason.UNIT_INCONSISTENT: "Reported units are inconsistent across recent filings.",
    AvailabilityReason.UNSUPPORTED_FORM_FAMILY: (
        "Files annual reports on a form CII does not support yet (for example Form 20-F)."
    ),
    AvailabilityReason.REPORTING_INACTIVE: "No periodic report was filed in the last 548 days.",
    AvailabilityReason.DEREGISTERED: "The issuer has filed a deregistration form with the SEC.",
    AvailabilityReason.CLASSIFICATION_REVIEW: (
        "The industry classification is awaiting manual review."
    ),
    AvailabilityReason.IDENTITY_REVIEW: (
        "The issuer's identity or relationships are awaiting manual review."
    ),
}

Severity = Literal["info", "caution", "critical"]

# How prominently each warning is shown (text always accompanies the colour: J §1 principle 4).
WARNING_SEVERITY: dict[WarningCode, Severity] = {
    WarningCode.STALE_AVAILABILITY: "caution",
    WarningCode.OVERDUE_FILING: "caution",
    WarningCode.PARTIAL_TIER: "caution",
    WarningCode.FACTS_MISSING: "critical",
    WarningCode.AMENDMENT_EVIDENCE: "info",
    WarningCode.RECAST_VALUES: "caution",
    WarningCode.NON_ALIGNED_FISCAL_PERIODS: "caution",
    WarningCode.NON_USD_UNITS: "caution",
    WarningCode.PARSE_LOW_CONFIDENCE: "caution",
    WarningCode.NOT_INDEXED: "caution",
    WarningCode.FOREIGN_DOMICILE: "info",
    WarningCode.TAG_SWITCH: "info",
    WarningCode.CONCEPT_VARIANT_USED: "info",
    WarningCode.NEGATIVE_DENOMINATOR: "critical",
    WarningCode.DEBT_COMPONENTS_PARTIAL: "caution",
    WarningCode.CALCULATED_NOT_ADJUSTED: "info",
    WarningCode.GROSS_PROFIT_MISMATCH: "caution",
    WarningCode.INCORPORATED_BY_REFERENCE: "info",
    WarningCode.EVIDENCE_BROADENED: "info",
    WarningCode.REQUIRES_FILING_LEVEL_XBRL: "caution",
}

# Short category used to group warnings in the UI: missing data, stale information, ambiguous
# reporting period, unsupported request, incomplete evidence, calculation limitation.
WARNING_CATEGORY: dict[WarningCode, str] = {
    WarningCode.STALE_AVAILABILITY: "Stale information",
    WarningCode.OVERDUE_FILING: "Stale information",
    WarningCode.PARTIAL_TIER: "Missing data",
    WarningCode.FACTS_MISSING: "Missing data",
    WarningCode.NOT_INDEXED: "Missing data",
    WarningCode.AMENDMENT_EVIDENCE: "Source context",
    WarningCode.RECAST_VALUES: "Ambiguous reporting period",
    WarningCode.NON_ALIGNED_FISCAL_PERIODS: "Ambiguous reporting period",
    WarningCode.NON_USD_UNITS: "Calculation limitation",
    WarningCode.PARSE_LOW_CONFIDENCE: "Incomplete evidence",
    WarningCode.INCORPORATED_BY_REFERENCE: "Incomplete evidence",
    WarningCode.EVIDENCE_BROADENED: "Incomplete evidence",
    WarningCode.FOREIGN_DOMICILE: "Source context",
    WarningCode.TAG_SWITCH: "Calculation limitation",
    WarningCode.CONCEPT_VARIANT_USED: "Calculation limitation",
    WarningCode.NEGATIVE_DENOMINATOR: "Calculation limitation",
    WarningCode.DEBT_COMPONENTS_PARTIAL: "Calculation limitation",
    WarningCode.CALCULATED_NOT_ADJUSTED: "Calculation limitation",
    WarningCode.GROSS_PROFIT_MISMATCH: "Calculation limitation",
    WarningCode.REQUIRES_FILING_LEVEL_XBRL: "Unsupported request",
}

_MESSAGE_MAX_CHARS = 300  # DataWarning.message


class _Defaults(dict[str, Any]):
    def __missing__(self, key: str) -> str:
        return "not stated"


def warning(
    code: WarningCode, *, issuer_id: UUID | None = None, **details: JsonScalar
) -> DataWarning:
    """Build a ``DataWarning`` whose message is the J §6 text with placeholders filled in.

    Placeholders are filled from ``details``; a missing or ``None`` detail reads "not stated".
    """
    present = _Defaults({key: value for key, value in details.items() if value is not None})
    message = WARNING_TEXTS[code].format_map(present)
    return DataWarning(
        code=code, message=message[:_MESSAGE_MAX_CHARS], issuer_id=issuer_id, details=dict(details)
    )


def reason_text(reason: AvailabilityReason) -> str:
    return AVAILABILITY_REASON_TEXTS[reason]


__all__ = [
    "AVAILABILITY_REASON_TEXTS",
    "WARNING_CATEGORY",
    "WARNING_SEVERITY",
    "WARNING_TEXTS",
    "Severity",
    "reason_text",
    "warning",
]
