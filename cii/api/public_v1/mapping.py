"""Pure translations from backend views to the canonical public API v1 wire models (ADR-0018).

Every function here takes values the backend already computed (``cii.contracts`` models and the
read views of ``cii.app_services``) and returns ``api_contract`` models. No function reads a store,
calls a provider or applies a domain rule; where the canonical contract asks for something the
backend does not know, the value is reported as unknown (``None``, an ``unavailable`` measure or a
``not_computable`` cell with a reason), never invented.

Conventions applied consistently:

* **Decimals** leave as fixed-point strings with at most ``DECIMAL_PLACES`` decimals.
* **Percent metrics.** The finance engine computes ratios (``unit: ratio``); a metric whose catalogue
  display form is ``percent`` is sent in percentage points, as the contract requires ("24.31" =
  24.31 %). The conversion is an exact ``Decimal`` multiplication by 100.
* **Identifiers** are stored identifiers: section ids are ``document_section.section_id`` values
  (A7), query ids are ``query_run_id`` values, calculation ids are ``calc_id`` values.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from typing import Literal, cast
from uuid import UUID

from api_contract.models import analysis as wa
from api_contract.models import common as wc
from api_contract.models import filings as wf
from api_contract.models import issuers as wi
from api_contract.models import research as wr
from api_contract.models import system as ws
from cii.app_services.public_views import SectionSummary, SectionText
from cii.contracts.agent import AnswerEnvelope, IssuerFreshness
from cii.contracts.app_views import (
    PROGRESS_LABELS,
    IssuerProfile,
    MetricSummary,
    ProgressEvent,
    ProgressStage,
)
from cii.contracts.calc import CalculationResult, MetricDefinition
from cii.contracts.calc_labels import result_label
from cii.contracts.citations import Citation
from cii.contracts.completeness import IndexCompleteness
from cii.contracts.data_warning import DataWarning
from cii.contracts.enums import (
    ArtifactClass,
    ArtifactStatus,
    ArtifactType,
    BusinessCategory,
    CalcStatus,
    CitationValidationStatus,
    EvidenceKind,
    ExpectedCoverageStatus,
    IndustryClassification,
    JobStatus,
    JobType,
    PolicyDecision,
    PublishedTier,
    RunStatus,
    StageStatus,
    WarningCode,
)
from cii.contracts.filing import Filing, SourceArtifact
from cii.contracts.issuer import CatalogueEntry
from cii.contracts.jobs import JobStatusView
from cii.contracts.warning_texts import WARNING_TEXTS

DECIMAL_PLACES = 10
_QUANT = Decimal(1).scaleb(-DECIMAL_PLACES)
_HUNDRED = Decimal(100)
_FORMS = {form.value for form in wc.FormCode}

# Display labels of the backend business categories (glossary §3.3); the label is the public value.
BUSINESS_CATEGORY_LABELS: dict[BusinessCategory, str] = {
    BusinessCategory.industrial_inorganic: "Industrial inorganic chemicals",
    BusinessCategory.plastics_resins_elastomers: "Plastics, resins and elastomers",
    BusinessCategory.industrial_organic: "Industrial organic chemicals",
    BusinessCategory.agricultural_chemicals: "Agricultural chemicals",
    BusinessCategory.specialty_chemicals: "Specialty chemicals",
    BusinessCategory.adhesives_sealants: "Adhesives and sealants",
    BusinessCategory.paints_coatings: "Paints and coatings",
    BusinessCategory.soaps_detergents_cleaning: "Soaps, detergents and cleaning",
    BusinessCategory.surface_active_agents: "Surface-active agents",
    BusinessCategory.industrial_gases: "Industrial gases",
    BusinessCategory.specialty_ingredients: "Specialty ingredients",
    BusinessCategory.personal_care_consumer: "Personal care and consumer",
    BusinessCategory.diversified_limited_chemical: "Diversified (limited chemical)",
    BusinessCategory.chemical_distribution: "Chemical distribution",
    BusinessCategory.pure_distribution: "Distribution",
    BusinessCategory.plastics_conversion: "Plastics conversion",
    BusinessCategory.pharma_biotech_diagnostics: "Pharma, biotech and diagnostics",
    BusinessCategory.retail: "Retail",
    BusinessCategory.services: "Services",
    BusinessCategory.non_operating_entity: "Non-operating entity",
    BusinessCategory.unknown: "Not classified",
}
CATEGORY_BY_LABEL: dict[str, BusinessCategory] = {v: k for k, v in BUSINESS_CATEGORY_LABELS.items()}

# Presentation grouping of the metric catalogue for the UI's metric picker (the catalogue has no
# category field). Unlisted metrics fall back by output unit: currency -> size, percent -> margins,
# ratio -> leverage.
METRIC_CATEGORIES: dict[str, wa.MetricCategory] = {
    "revenue_growth_yoy_fy": "growth",
    "revenue_growth_yoy_quarter": "growth",
    "operating_income_growth_yoy_fy": "growth",
    "gross_margin_fy": "margins",
    "operating_margin_fy": "margins",
    "net_profit_margin_fy": "margins",
    "operating_cash_flow_margin_fy": "cash_flow",
    "ebitda_oi_plus_da_v1": "profitability",
    "operating_income_fy": "profitability",
    "net_income_fy": "profitability",
    "gross_profit_fy": "profitability",
    "current_ratio": "liquidity",
    "working_capital": "liquidity",
    "total_debt_v1": "leverage",
    "debt_to_equity_v1": "leverage",
    "interest_coverage_oi_v1": "leverage",
    "free_cash_flow_v1": "cash_flow",
    "cash_conversion_fy": "cash_flow",
    "operating_cash_flow_fy": "cash_flow",
    "return_on_assets_avg_fy": "returns",
    "capex_fy": "capital_intensity",
    "revenue_fy": "size",
    "cost_of_revenue_fy": "size",
    "total_assets": "size",
    "total_liabilities": "size",
}


# --- scalars ------------------------------------------------------------------------------------


def decimal_str(value: Decimal) -> str:
    """Fixed-point text with at most ``DECIMAL_PLACES`` decimals (never exponent notation)."""
    if not value.is_finite():
        raise ValueError("a financial value must be finite")
    with localcontext() as ctx:
        ctx.prec = 60  # enough for any reported magnitude plus the decimal places
        quantized = value.quantize(_QUANT, rounding=ROUND_HALF_EVEN)
    text = format(quantized, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def clip(text: str | None, limit: int) -> str | None:
    if text is None:
        return None
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def form_code(form: str | None) -> wc.FormCode | None:
    return wc.FormCode(form) if form in _FORMS else None


def measure(value: int | None, reason: str | None = None) -> wc.Measure:
    if value is None:
        return wc.unavailable(reason or "Not measured by this deployment.")
    return wc.available(value)


# --- warnings -----------------------------------------------------------------------------------


def _severity(code: str) -> Literal["info", "caution", "critical"]:
    if code.endswith(("CONFLICT", "MISSING", "MISMATCH")) or "STALE" in code:
        return "caution"
    if code.startswith(("CALCULATED", "NOT_")):
        return "info"
    return "caution"


def data_warning(warning: DataWarning, cik_by_issuer: dict[UUID, str]) -> wc.DataWarning:
    code = warning.code.value.upper()
    return wc.DataWarning(
        code=code if re.fullmatch(r"[A-Z][A-Z0-9_]*", code) else "DATA_WARNING",
        message=clip(warning.message, 400) or code,
        severity=_severity(code),
        cik=cik_by_issuer.get(warning.issuer_id) if warning.issuer_id else None,
    )


def note(code: str, message: str, *, severity: Literal["info", "caution", "critical"] = "info", cik: str | None = None) -> wc.DataWarning:
    return wc.DataWarning(code=code, message=clip(message, 400) or code, severity=severity, cik=cik)


# --- catalogue ----------------------------------------------------------------------------------


def classification(value: IndustryClassification) -> wi.Classification:
    if value is IndustryClassification.core:
        return wi.Classification.CORE
    if value is IndustryClassification.adjacent:
        return wi.Classification.ADJACENT
    return wi.Classification.REVIEW_REQUIRED  # excluded issuers never reach the public API


def tier(entry: CatalogueEntry) -> wi.AvailabilityTier:
    if entry.published_tier is PublishedTier.A:
        return wi.AvailabilityTier.A
    if entry.published_tier is PublishedTier.B:
        return wi.AvailabilityTier.B
    return wi.AvailabilityTier.C  # C, a tier under review, or not yet evaluated


def readiness(entry: CatalogueEntry, research_ready: bool) -> wi.Readiness:
    if not entry.selectable:
        return wi.Readiness.NOT_AVAILABLE
    if entry.research_readiness == "indexed":
        return wi.Readiness.INDEXED if research_ready else wi.Readiness.NOT_AVAILABLE
    if entry.research_readiness == "facts_only":
        return wi.Readiness.FACTS_ONLY
    return wi.Readiness.METADATA_ONLY


def domicile(entry: CatalogueEntry) -> wi.Domicile:
    jurisdiction = entry.incorporation_jurisdiction or entry.incorporation_country or "Unknown"
    if entry.us_domiciled is True:
        label = f"US-domiciled · {jurisdiction}" if jurisdiction != "Unknown" else "US-domiciled"
    elif entry.us_domiciled is False:
        label = f"Incorporated in {jurisdiction} · US-listed"
    else:
        label = "Domicile not determined"
    return wi.Domicile(
        us_domiciled=entry.us_domiciled is True,
        jurisdiction=clip(jurisdiction, 80) or "Unknown",
        label=clip(label, 120) or "Domicile not determined",
    )


def tickers(profile: IssuerProfile | None, entry: CatalogueEntry) -> list[wi.TickerAlias]:
    if profile is not None and profile.ticker_observations:
        observed = sorted(
            profile.ticker_observations, key=lambda t: (not t.is_current, t.ticker)
        )
        return [
            wi.TickerAlias(
                ticker=t.ticker,
                exchange=clip(t.exchange, 24),
                observed_from=t.first_observed_at.date(),
                observed_to=None if t.is_current else t.last_observed_at.date(),
            )
            for t in observed
        ]
    exchanges = list(entry.exchanges)
    return [
        wi.TickerAlias(ticker=t, exchange=clip(exchanges[i], 24) if i < len(exchanges) else None)
        for i, t in enumerate(entry.tickers)
    ]


def _current_sic(profile: IssuerProfile | None) -> tuple[str, str]:
    if profile is not None and profile.sic_observations:
        current = next((s for s in profile.sic_observations if s.is_current), profile.sic_observations[0])
        return current.sic, clip(current.sic_description, 120) or "SIC description not recorded"
    return "0000", "SIC not recorded"


def entry_warnings(entry: CatalogueEntry) -> list[wc.DataWarning]:
    warnings: list[wc.DataWarning] = []
    cik = entry.issuer.cik
    if entry.is_stale:
        warnings.append(
            note("AVAILABILITY_STALE", "The last availability check is older than the refresh window.", severity="caution", cik=cik)
        )
    if entry.published_tier is PublishedTier.REVIEW_REQUIRED:
        warnings.append(
            note("AVAILABILITY_REVIEW_REQUIRED", "The data availability tier is under manual review.", severity="caution", cik=cik)
        )
    if entry.published_tier is None:
        warnings.append(note("AVAILABILITY_NOT_EVALUATED", "Data availability has not been evaluated yet.", severity="caution", cik=cik))
    if entry.last_attempt_status == "failed":
        warnings.append(
            note("AVAILABILITY_CHECK_FAILED", "The most recent availability check failed; the data shown is from the last successful check.", severity="caution", cik=cik)
        )
    for reason in entry.failure_reasons[:3]:
        code = reason.value.upper()
        text = AVAILABILITY_PHRASES.get(code, code.replace("_", " ").lower())
        warnings.append(note(code if re.fullmatch(r"[A-Z][A-Z0-9_]*", code) else "AVAILABILITY_REASON", f"Availability check: {text}.", severity="caution", cik=cik))
    return warnings


def issuer_summary(entry: CatalogueEntry, profile: IssuerProfile | None, *, research_ready: bool) -> wi.IssuerSummary:
    sic, sic_description = _current_sic(profile)
    return wi.IssuerSummary(**_summary_fields(entry, profile, research_ready, sic, sic_description))


def _summary_fields(
    entry: CatalogueEntry, profile: IssuerProfile | None, research_ready: bool, sic: str, sic_description: str
) -> dict[str, object]:
    return {
        "cik": entry.issuer.cik,
        "name": clip(entry.issuer.name, 200),
        "tickers": tickers(profile, entry),
        "business_category": BUSINESS_CATEGORY_LABELS.get(entry.business_category, "Not classified"),
        "sic": sic,
        "sic_description": sic_description,
        "domicile": domicile(entry),
        "classification": classification(entry.classification),
        "availability_tier": tier(entry),
        "readiness": readiness(entry, research_ready),
        "research_ready": research_ready,
        "last_availability_check_at": entry.last_success_at,
        "latest_filing": None,
        "latest_qualifying_filing_date": entry.latest_tracked_filing_date,
        "filing_counts_365d": {
            "10-K": entry.tenk_count,
            "10-Q": entry.tenq_count,
            "8-K": entry.eightk_selected_count,
        },
        "warnings": entry_warnings(entry),
    }


def _latest_by_form(filings: Sequence[Filing]) -> dict[str, Filing]:
    latest: dict[str, Filing] = {}
    for filing in filings:  # newest first
        code = form_code(filing.form)
        if code is not None and code.value not in latest:
            latest[code.value] = filing
    return latest


_COVERAGE_STATUS: dict[ExpectedCoverageStatus, Literal["current", "overdue", "none_expected", "unknown"]] = {
    ExpectedCoverageStatus.current: "current",
    ExpectedCoverageStatus.overdue: "overdue",
    ExpectedCoverageStatus.not_periodic_filer: "none_expected",
    ExpectedCoverageStatus.insufficient_history: "unknown",
    ExpectedCoverageStatus.unsupported_form_family: "unknown",
}


def issuer_detail(
    entry: CatalogueEntry,
    profile: IssuerProfile,
    *,
    research_ready: bool,
    filings: Sequence[Filing],
    partially_indexed: int = 0,
) -> wi.IssuerDetail:
    sic, sic_description = _current_sic(profile)
    fields = _summary_fields(entry, profile, research_ready, sic, sic_description)
    latest = _latest_by_form(filings)
    newest = next((f for f in filings if form_code(f.form) is not None), None)
    if newest is not None:
        fields["latest_filing"] = wi.LatestFiling(
            form=form_code(newest.form), filing_date=newest.filing_date, accession=newest.accession_number
        )
    availability = profile.availability
    counts = {"10-K": entry.tenk_count, "10-Q": entry.tenq_count, "8-K": entry.eightk_selected_count}
    form_rows: list[wi.FormAvailability] = []
    for form, count in counts.items():
        last = latest.get(form)
        expected = availability is not None and availability.expected_next_form == form
        form_rows.append(
            wi.FormAvailability(
                form=wc.FormCode(form),
                count_365d=count,
                latest_filing_date=last.filing_date if last else None,
                latest_accession=last.accession_number if last else None,
                next_expected_due=(availability.adjusted_due or availability.statutory_due) if expected and availability else None,
                status=_COVERAGE_STATUS.get(availability.expected_coverage_status, "unknown") if expected and availability else ("none_expected" if form == "8-K" else "unknown"),
            )
        )
    concepts = [
        wi.ConceptCoverage(
            concept=clip(c.group, 80) or c.group,
            present=c.present,
            tag_used=clip(c.tag, 120),
            latest_period_end=c.period_end,
        )
        for c in entry.core_concept_coverage
    ]
    present = sum(1 for c in concepts if c.present)
    facts_status: Literal["available", "partial", "missing", "not_checked"]
    if availability is None or availability.companyfacts_status.value == "not_tested":
        facts_status = "not_checked"
    elif availability.companyfacts_status.value != "ok":
        facts_status = "missing"
    else:
        facts_status = "available" if concepts and present == len(concepts) else "partial"
    indexed = len(profile.indexed_filings)
    tracked = len([f for f in filings if form_code(f.form) is not None])
    in_progress = any(StageStatus.running in (f.stage_status.fetch, f.stage_status.parse, f.stage_status.index) for f in filings)
    failed = any(StageStatus.failed in (f.stage_status.fetch, f.stage_status.parse, f.stage_status.index) for f in filings)
    ingestion: Literal["complete", "partial", "in_progress", "failed", "not_started"]
    if in_progress:
        ingestion = "in_progress"
    elif partially_indexed:
        ingestion = "partial"
    elif tracked and indexed >= tracked:
        ingestion = "complete"
    elif failed:
        ingestion = "failed"
    elif indexed:
        ingestion = "partial"
    else:
        ingestion = "not_started"
    eligibility = profile.eligibility
    cik = entry.issuer.cik
    return wi.IssuerDetail(
        **fields,
        former_names=[
            wi.FormerName(name=clip(a.name, 200) or a.name, from_date=a.sec_valid_from, to_date=a.sec_valid_to)
            for a in profile.former_names
        ],
        business_description=None,
        business_description_source=None,
        sic_observations=[
            wi.SicObservation(
                sic=s.sic,
                description=clip(s.sic_description, 120) or "SIC description not recorded",
                source=s.source,
                observed_on=s.last_observed_at.date(),
            )
            for s in profile.sic_observations
        ],
        eligibility=(
            wi.EligibilityDecision(
                classification=classification(eligibility.classification),
                basis="manual" if eligibility.decision_basis.value == "manual" else "rule",
                rules_version=clip(eligibility.rules_version, 40) or "unknown",
                rationale=clip(eligibility.rationale, 800) or "The rule that classified this issuer recorded no rationale text.",
                reason_codes=list(eligibility.reason_codes),
                reviewer=clip(eligibility.decided_by, 80) if eligibility.decision_basis.value == "manual" else None,
                decided_at=eligibility.decided_at,
            )
            if eligibility is not None
            else wi.EligibilityDecision(
                classification=classification(entry.classification),
                basis="rule",
                rules_version="unknown",
                rationale="No eligibility decision is recorded for this issuer.",
            )
        ),
        filer_category=clip(profile.filer_category, 60),
        fiscal_year_end=profile.fiscal_year_end_mmdd if profile.fiscal_year_end_mmdd and re.fullmatch(r"[0-9]{4}", profile.fiscal_year_end_mmdd) else None,
        form_availability=form_rows,
        latest_reporting_period=None,
        company_facts=wi.CompanyFactsCoverage(
            status=facts_status,
            concepts_required=len(concepts),
            concepts_present=present,
            last_fetched_at=availability.check_time if availability else None,
            concepts=concepts,
        ),
        data_quality=wi.DataQuality(
            ingestion_status=ingestion,
            last_ingestion_at=None,
            indexed_filings=indexed,
            total_tracked_filings=tracked,
            issues=[wi.QualityIssue(code=w.code, severity=w.severity, message=clip(w.message, 300) or w.code) for w in entry_warnings(entry)],
        ),
        source_references=[
            wi.SourceReference(label="SEC submissions (JSON)", kind="submissions", url=f"https://data.sec.gov/submissions/CIK{cik}.json"),
            wi.SourceReference(label="SEC Company Facts (JSON)", kind="company_facts", url=f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"),
            wi.SourceReference(label="EDGAR company filings", kind="company_page", url=f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=&dateb=&owner=include&count=40"),
        ],
    )


def facets(entries: Iterable[CatalogueEntry], sic_of: dict[str, tuple[str, str]]) -> wi.CatalogueFacets:
    def count(values: Iterable[tuple[str, str]]) -> list[wi.FacetValue]:
        tally: dict[tuple[str, str], int] = {}
        for value in values:
            tally[value] = tally.get(value, 0) + 1
        return [
            wi.FacetValue(value=clip(v, 80) or v, label=clip(label, 120) or v, count=n)
            for (v, label), n in sorted(tally.items(), key=lambda item: (-item[1], item[0][0]))
        ]

    rows = list(entries)
    labels = {"core": "Core", "adjacent": "Adjacent", "review_required": "Review required"}
    return wi.CatalogueFacets(
        business_categories=count(
            (BUSINESS_CATEGORY_LABELS.get(e.business_category, "Not classified"),) * 2 for e in rows
        ),
        sic_codes=count(sic_of.get(e.issuer.cik, ("0000", "SIC not recorded")) for e in rows),
        classifications=count(
            (classification(e.classification).value, labels[classification(e.classification).value]) for e in rows
        ),
        availability_tiers=count(
            (tier(e).value, {"A": "A · Ready", "B": "B · Partial", "C": "C · Unavailable"}[tier(e).value]) for e in rows
        ),
    )


def sic_pair(profile: IssuerProfile | None) -> tuple[str, str]:
    return _current_sic(profile)


# --- filings ------------------------------------------------------------------------------------


def processing(
    filing: Filing, completeness: IndexCompleteness | None = None
) -> Literal["complete", "partial", "in_progress", "failed", "not_started"]:
    """Overall state of a filing. Indexing is judged by the serving index's chunk entries when
    known (``completeness``): a filing with unembedded or failed chunks is ``partial``, never
    ``complete``."""
    stages = filing.stage_status
    states = (stages.fetch, stages.parse, stages.validate, stages.index)
    if StageStatus.failed in (stages.fetch, stages.parse, stages.validate):
        return "failed"
    if completeness is not None and completeness.state != "not_started":
        return completeness.state
    if StageStatus.failed in states:
        return "failed"
    if stages.index is StageStatus.succeeded:
        return "complete"
    if StageStatus.running in states:
        return "in_progress"
    if StageStatus.succeeded in states:
        return "partial"
    return "not_started"


_COMPLETENESS_STAGE: dict[str, wf.StageState] = {
    "complete": wf.StageState.SUCCEEDED,
    "partial": wf.StageState.PARTIAL,
    "in_progress": wf.StageState.RUNNING,
    "failed": wf.StageState.FAILED,
}


def _index_stage(
    status: StageStatus, completeness: IndexCompleteness | None
) -> tuple[wf.StageState, str | None]:
    """Embedded/indexed stage state from the serving index's chunk entries when known."""
    if completeness is None or completeness.state == "not_started":
        return _STAGE_STATE[status], None
    return _COMPLETENESS_STAGE[completeness.state], completeness.message()


def filing_cik(filing: Filing, preferred: str | None = None) -> str:
    linked = [link.cik for link in filing.linked_issuers]
    if preferred and preferred in linked:
        return preferred
    if linked:
        return linked[0]
    return filing.archive_cik or filing.submitter_cik


def filing_summary(
    filing: Filing,
    *,
    issuer_name: str,
    cik: str,
    completeness: IndexCompleteness | None = None,
) -> wf.FilingSummary | None:
    form = form_code(filing.form)
    if form is None:
        return None
    return wf.FilingSummary(
        cik=cik,
        issuer_name=clip(issuer_name, 200) or cik,
        accession=filing.accession_number,
        form=form,
        filing_date=filing.filing_date,
        period_of_report=filing.report_date,
        primary_document=clip(filing.primary_document, 200) or "(not recorded)",
        is_amendment=filing.is_amendment,
        items=list(filing.items)[:20],
        sec_document_url=filing.sec_primary_document_url,
        sec_index_url=filing.sec_filing_index_url,
        processing=processing(filing, completeness),
    )


_STAGE_STATE: dict[StageStatus, wf.StageState] = {
    StageStatus.not_requested: wf.StageState.PENDING,
    StageStatus.pending: wf.StageState.PENDING,
    StageStatus.running: wf.StageState.RUNNING,
    StageStatus.succeeded: wf.StageState.SUCCEEDED,
    StageStatus.failed: wf.StageState.FAILED,
    StageStatus.skipped: wf.StageState.SKIPPED,
}
_ARTIFACT_KIND: dict[ArtifactType, Literal["primary_document", "exhibit", "xbrl_instance", "financial_report", "index", "other"]] = {
    ArtifactType.primary_document: "primary_document",
    ArtifactType.exhibit: "exhibit",
    ArtifactType.xbrl_instance: "xbrl_instance",
    ArtifactType.filing_index_json: "index",
    ArtifactType.filing_header: "index",
}
_PRESERVED = frozenset({ArtifactStatus.stored, ArtifactStatus.verified})


def artifact_view(artifact: SourceArtifact) -> wf.ArtifactView:
    http = artifact.http
    return wf.ArtifactView(
        artifact_id=str(artifact.artifact_id),
        kind=_ARTIFACT_KIND.get(artifact.artifact_type, "other"),
        document_name=clip(artifact.document_name, 200) or artifact.artifact_type.value,
        content_type=clip(artifact.mime_type, 80) or "application/octet-stream",
        size_bytes=artifact.byte_size,
        sha256=artifact.sha256,  # over the original, uncompressed bytes (F §4.3)
        preserved=artifact.status in _PRESERVED,
        retrieved_at=http.retrieved_at if http else None,
        sec_url=http.sec_source_url if http else None,
    )


def section_view(summary: SectionSummary, filing: Filing) -> wf.SectionView:
    section = summary.section
    label = clip(section.section_title or section.section_code.replace("_", " "), 160) or section.section_code
    item = re.fullmatch(r"(?:.*\.)?item_?([0-9]{1,2}[a-z]?)", section.section_code, re.IGNORECASE)
    return wf.SectionView(
        section_id=str(section.section_id),
        label=label,
        item=item.group(1).upper() if item else None,
        chunk_count=summary.chunk_count,
        parse_confidence=section.extraction_confidence.value,
        locator=clip(f"{filing.form} {filing.accession_number} · {label}", 200) or label,
    )


def filing_detail(
    filing: Filing,
    *,
    issuer_name: str,
    cik: str,
    artifacts: Sequence[SourceArtifact],
    sections: Sequence[SectionSummary],
    chunk_count: int,
    fact_count: int | None,
    has_xbrl_instance: bool,
    completeness: IndexCompleteness | None = None,
) -> wf.FilingDetail | None:
    summary = filing_summary(
        filing, issuer_name=issuer_name, cik=cik, completeness=completeness
    )
    if summary is None:
        return None
    originals = [a for a in artifacts if a.artifact_class is ArtifactClass.original]
    stages = filing.stage_status
    primary = next((a for a in originals if a.artifact_type is ArtifactType.primary_document), None)
    archived = (
        wf.StageState.SUCCEEDED
        if primary is not None and primary.status in _PRESERVED
        else (wf.StageState.FAILED if primary is not None and primary.status is ArtifactStatus.failed else wf.StageState.PENDING)
    )
    xbrl_state = wf.StageState.SUCCEEDED if fact_count else wf.StageState.PENDING
    xbrl_message = (
        f"{fact_count} Company Facts values are loaded for this accession."
        if fact_count
        else ("Company Facts values for this accession are not loaded." if fact_count == 0 else "Not measured.")
    )
    chunked = wf.StageState.SUCCEEDED if chunk_count else _STAGE_STATE[stages.validate]
    index_ready = stages.index is StageStatus.succeeded
    index_state, index_message = _index_stage(stages.index, completeness)
    return wf.FilingDetail(
        **summary.model_dump(),
        stages=[
            wf.ProcessingStage(stage="retrieved", state=_STAGE_STATE[stages.fetch]),
            wf.ProcessingStage(stage="archived", state=archived),
            wf.ProcessingStage(stage="parsed", state=_STAGE_STATE[stages.parse]),
            wf.ProcessingStage(stage="xbrl_extracted", state=xbrl_state, message=xbrl_message),
            wf.ProcessingStage(stage="chunked", state=chunked, message=f"{chunk_count} canonical chunks." if chunk_count else None),
            wf.ProcessingStage(stage="embedded", state=index_state, message=index_message),
            wf.ProcessingStage(stage="indexed", state=index_state, message=index_message),
        ],
        artifacts=[artifact_view(a) for a in originals],
        sections=[section_view(s, filing) for s in sections],
        xbrl=wf.XbrlSummary(
            available=bool(fact_count) or has_xbrl_instance,
            fact_count=fact_count or 0,
            taxonomy="us-gaap" if (fact_count or has_xbrl_instance) else None,
        ),
        chunk_count=chunk_count,
        index_ready=index_ready,
    )


def section_excerpt(text: SectionText, filing: Filing) -> wf.SectionExcerpt:
    section = text.section
    label = clip(section.section_title or section.section_code.replace("_", " "), 160) or section.section_code
    return wf.SectionExcerpt(
        section_id=str(section.section_id),
        label=label,
        text=text.text,
        truncated=text.truncated,
        locator=clip(f"{filing.form} {filing.accession_number} · {label}", 200) or label,
        chunk_ids=[str(c) for c in text.chunk_ids],
    )


# --- jobs ---------------------------------------------------------------------------------------

_JOB_KIND: dict[JobType, Literal["catalogue_refresh", "availability_check", "filing_ingest", "xbrl_extract", "index_build"]] = {
    JobType.discovery_run: "catalogue_refresh",
    JobType.submissions_refresh: "catalogue_refresh",
    JobType.availability_refresh: "availability_check",
    JobType.companyfacts_refresh: "xbrl_extract",
    JobType.filing_ingest: "filing_ingest",
    JobType.filing_reparse: "filing_ingest",
    JobType.index_build: "index_build",
    JobType.index_activate: "index_build",
}
_JOB_STATUS: dict[JobStatus, Literal["queued", "running", "succeeded", "failed"]] = {
    JobStatus.queued: "queued",
    JobStatus.running: "running",
    JobStatus.succeeded: "succeeded",
    JobStatus.failed: "failed",
    JobStatus.dead_letter: "failed",
    JobStatus.cancelled: "failed",
}


def job_summary(job: JobStatusView) -> ws.JobSummary | None:
    kind = _JOB_KIND.get(job.job_type)
    if kind is None:
        return None  # operator jobs (integrity, retention, evaluation, preflight) are not public
    key = job.subject_key or ""
    cik = key if re.fullmatch(r"[0-9]{10}", key) else None
    accession = key if re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", key) else None
    error = job.last_error
    return ws.JobSummary(
        job_id=str(job.job_id),
        kind=kind,
        status=_JOB_STATUS[job.status],
        cik=cik,
        accession=accession,
        started_at=job.started_at,
        finished_at=job.finished_at,
        error_code=error.code.value if error else None,
        message=clip(error.user_message, 200) if error else None,
    )


# --- metrics and calculations -------------------------------------------------------------------


def _formula(node: object, roles: dict[str, str]) -> str:
    op = getattr(node, "op", None)
    if isinstance(node, str):
        return roles.get(node, node)
    args = [_formula(a, roles) for a in getattr(node, "args", [])]
    if op == "div" and len(args) == 2:
        return f"{_wrap(args[0])} / {_wrap(args[1])}"
    if op == "sub" and len(args) == 2:
        return f"{args[0]} − {_wrap(args[1])}"
    if op == "add":
        return " + ".join(args)
    if op == "mul":
        return " × ".join(_wrap(a) for a in args)
    if op == "neg" and args:
        return f"−{_wrap(args[0])}"
    if op == "avg":
        return f"average({', '.join(args)})"
    if op == "const":
        value = getattr(node, "value", None)
        return decimal_str(value) if isinstance(value, Decimal) else str(value)
    if op == "rule":
        return f"rule {getattr(node, 'name', '')}".strip()
    return args[0] if args else str(op)


def _wrap(text: str) -> str:
    return f"({text})" if any(sym in text for sym in (" + ", " − ", " / ")) else text


def metric_unit(definition: MetricDefinition) -> wa.MetricUnit:
    unit = definition.output.unit.lower()
    if unit == "usd":
        return "usd"
    if definition.output.display == "percent":
        return "percent"
    if unit in ("ratio", "pure"):
        return "ratio"
    return "pure"


def metric_def(definition: MetricDefinition) -> wa.MetricDef:
    roles = {inp.role: (inp.group or inp.metric or inp.role) for inp in definition.inputs}
    unit = metric_unit(definition)
    category = METRIC_CATEGORIES.get(
        definition.id, "size" if unit == "usd" else ("margins" if unit == "percent" else "leverage")
    )
    return wa.MetricDef(
        id=definition.id,
        label=clip(definition.name, 80) or definition.id,
        category=category,
        unit=unit,
        definition=clip(definition.definition, 400) or definition.name,
        formula=clip(_formula(definition.expression, roles), 300) or definition.id,
        non_equivalence_note=clip("Not equivalent to: " + "; ".join(definition.not_equivalent_to), 300)
        if definition.not_equivalent_to
        else None,
    )


def metric_def_from_summary(summary: MetricSummary) -> wa.MetricDef:
    """Fallback when only the summary row is available (no expression tree)."""
    unit: wa.MetricUnit = "usd" if summary.unit.lower() == "usd" else ("percent" if summary.display == "percent" else "ratio")
    return wa.MetricDef(
        id=summary.metric_id,
        label=clip(summary.name, 80) or summary.metric_id,
        category=METRIC_CATEGORIES.get(summary.metric_id, "size" if unit == "usd" else "margins" if unit == "percent" else "leverage"),
        unit=unit,
        definition=clip(summary.definition, 400) or summary.name,
        formula=clip(summary.formula, 300) or summary.metric_id,
        non_equivalence_note=clip("Not equivalent to: " + "; ".join(summary.not_equivalent_to), 300) if summary.not_equivalent_to else None,
    )


def wire_value(value: Decimal, unit: wa.MetricUnit) -> str:
    return decimal_str(value * _HUNDRED if unit == "percent" else value)


def period_ref(result: CalculationResult) -> wc.PeriodRef:
    trace = result.trace
    label = trace.period_label
    match = re.fullmatch(r"FY(\d{4})", label)
    quarter = re.fullmatch(r"Q([1-4])\s*(?:FY)?(\d{4})|FY(\d{4})Q([1-4])", label)
    fiscal_year = int(match.group(1)) if match else None
    fiscal_period: Literal["FY", "Q1", "Q2", "Q3", "Q4"] | None = "FY" if match else None
    if quarter:
        q = quarter.group(1) or quarter.group(4)
        year = quarter.group(2) or quarter.group(3)
        fiscal_year, fiscal_period = int(year), cast(Literal["Q1", "Q2", "Q3", "Q4"], f"Q{q}")
    return wc.PeriodRef(
        start=trace.period_start,
        end=trace.period_end,
        fiscal_year=fiscal_year if fiscal_year and 1990 <= fiscal_year <= 2100 else None,
        fiscal_period=fiscal_period,
        label=clip(label, 40) or str(trace.period_end),
    )


_CELL_STATUS: dict[CalcStatus, Literal["ok", "ok_with_warnings", "not_computable", "not_meaningful", "conflict"]] = {
    CalcStatus.ok: "ok",
    CalcStatus.ok_with_warnings: "ok_with_warnings",
    CalcStatus.not_computable: "not_computable",
    CalcStatus.not_meaningful: "not_meaningful",
    CalcStatus.conflict: "conflict",
}


REASON_PHRASES: dict[str, str] = {  # conventions §3.7 CALC_* / FACTS_* codes
    "CALC_MISSING_INPUT": "a required reported value is missing",
    "CALC_DIVISION_BY_ZERO": "the denominator is zero",
    "CALC_NOT_MEANINGFUL": "the result would not be meaningful (for example a negative base)",
    "CALC_PERIOD_MISMATCH": "the inputs cover different periods",
    "CALC_UNIT_MISMATCH": "the inputs use different units",
    "FACTS_NOT_AVAILABLE": "no reported facts cover this period",
    "FACTS_NOT_FOUND": "the issuer reports no facts for this concept",
    "FACTS_MISSING": "a reported value is missing",
    "FACTS_CONFLICT": "reported values conflict",
    "FACTS_ERROR": "the reported facts could not be read",
}
AVAILABILITY_PHRASES: dict[str, str] = {
    "SUBMISSIONS_FETCH_FAILED": "the latest SEC submissions could not be fetched; the previous result is kept",
    "PRIMARY_DOWNLOAD_FAILED": "a primary filing document could not be downloaded",
    "COMPANYFACTS_ERROR": "SEC Company Facts could not be read",
    "COMPANYFACTS_NOT_FOUND": "SEC Company Facts are not published for this issuer",
    "ANNUAL_OVERDUE": "the annual report is overdue",
    "QUARTERLY_OVERDUE": "a quarterly report is overdue",
    "NT_FILED_PENDING": "a late-filing notice (NT) was filed and the report is pending",
    "CORE_CONCEPT_MISSING": "a core financial concept is missing from Company Facts",
}


def reason_text(result: CalculationResult) -> str | None:
    """Why a result has no value, in words, with the engine's reason codes kept for support."""
    if result.value is not None:
        return None
    codes = [code.value for code in result.reasons]
    words = "; ".join(REASON_PHRASES.get(code, code.replace("_", " ").lower()) for code in codes) or "no reason recorded"
    status = result.status.value.replace("_", " ").capitalize()
    suffix = f" ({', '.join(codes)})" if codes else ""
    return clip(f"{status}: {words}{suffix}.", 300)


def fact_sources(result: CalculationResult, cik: str) -> list[wa.FactSource]:
    """One source per filing used, from the calculation's own inputs and citations (never inferred)."""
    sources: list[wa.FactSource] = []
    seen: set[tuple[str, str]] = set()
    for item in result.trace.inputs:
        fact = item.fact
        if fact is None:
            continue
        form = form_code(fact.form)
        key = (fact.accession_number, f"{fact.taxonomy}:{fact.tag}")
        if form is None or key in seen:
            continue
        seen.add(key)
        sources.append(
            wa.FactSource(
                cik=fact.cik,
                accession=fact.accession_number,
                form=form,
                filing_date=fact.filed_date,
                concept=clip(f"{fact.taxonomy}:{fact.tag}", 120) or fact.tag,
                sec_document_url=None,
                sec_index_url=item.sec_filing_url,
            )
        )
    if not sources:
        for ref in result.citations:
            form = form_code(ref.form)
            if form is None:
                continue
            sources.append(
                wa.FactSource(
                    cik=ref.archive_cik or cik,
                    accession=ref.accession_number,
                    form=form,
                    filing_date=ref.filing_date,
                    concept="derived",
                    sec_document_url=ref.sec_primary_document_url,
                    sec_index_url=ref.sec_filing_index_url,
                )
            )
    return sources


def metric_cell(result: CalculationResult, definition: wa.MetricDef, cik: str, cik_by_issuer: dict[UUID, str]) -> wa.MetricCell:
    status = _CELL_STATUS[result.status]
    sources = fact_sources(result, cik)
    computed = result.value is not None and bool(sources)
    if result.value is not None and not sources:
        # The contract forbids a computed value without a source filing; report it as such.
        return wa.MetricCell(
            cik=cik,
            metric_id=result.metric_id,
            status="not_computable",
            reason="The value has no traceable source filing and is withheld.",
            calculation_id=str(result.calc_id),
            warnings=[data_warning(w, cik_by_issuer) for w in result.warnings],
        )
    return wa.MetricCell(
        cik=cik,
        metric_id=result.metric_id,
        status=status,
        value=wire_value(result.value, definition.unit) if computed and result.value is not None else None,
        unit=definition.unit if computed else None,
        currency="USD" if computed and definition.unit == "usd" else None,
        period=period_ref(result),
        sources=sources,
        warnings=[data_warning(w, cik_by_issuer) for w in result.warnings],
        reason=reason_text(result),
        calculation_id=str(result.calc_id),
    )


def missing_cell(cik: str, metric_id: str, reason: str) -> wa.MetricCell:
    return wa.MetricCell(cik=cik, metric_id=metric_id, status="not_computable", reason=clip(reason, 300))


def calculation_result(
    result: CalculationResult, definition: wa.MetricDef, *, cik: str, issuer_name: str, cik_by_issuer: dict[UUID, str]
) -> wr.CalculationResult:
    cell = metric_cell(result, definition, cik, cik_by_issuer)
    inputs = [
        wr.CalcInput(
            label=clip(item.role.replace("_", " "), 120) or item.role,
            concept=clip(f"{item.fact.taxonomy}:{item.fact.tag}", 120) or item.fact.tag,
            value=decimal_str(item.fact.value_numeric),
            unit=clip(item.fact.unit, 24) or "",
            period=wc.PeriodRef(
                start=item.fact.period_start,
                end=item.fact.period_end,
                fiscal_year=item.fact.reported_fiscal_year if item.fact.reported_fiscal_year and 1990 <= item.fact.reported_fiscal_year <= 2100 else None,
                label=clip(f"{item.fact.reported_fiscal_period or ''} {item.fact.reported_fiscal_year or item.fact.period_end.year}".strip(), 40) or str(item.fact.period_end),
            ),
            accession=item.fact.accession_number,
            cik=item.fact.cik,
            sec_document_url=None,
        )
        for item in result.trace.inputs
        if item.fact is not None
    ]
    return wr.CalculationResult(
        calculation_id=str(result.calc_id),
        metric_id=result.metric_id,
        label=clip(result_label(result, definition.label), 80) or definition.label,
        cik=cik,
        issuer_name=clip(issuer_name, 200) or cik,
        status=cell.status,
        value=cell.value,
        unit=cell.unit,
        currency=cell.currency,
        period=cell.period,
        formula=definition.formula,
        inputs=inputs,
        warnings=cell.warnings,
        citation_labels=[],
    )


# --- research -----------------------------------------------------------------------------------

_STEP_IDS: dict[ProgressStage, Literal["scope", "plan", "retrieve", "calculate", "write", "verify"]] = {
    ProgressStage.checking_scope: "scope",
    ProgressStage.planning: "plan",
    ProgressStage.retrieving_evidence: "retrieve",
    ProgressStage.calculating: "calculate",
    ProgressStage.writing: "write",
    ProgressStage.verifying_citations: "verify",
}
_STEP_STATE: dict[str, Literal["pending", "running", "done", "skipped"]] = {
    "started": "running",
    "completed": "done",
    "skipped": "skipped",
    "failed": "skipped",  # the failure itself is reported by the query's error
}


def progress_steps(events: Sequence[ProgressEvent], *, finished: bool) -> list[wr.ProgressStep]:
    latest: dict[ProgressStage, str] = {}
    for event in events:
        latest[event.stage] = event.state
    steps: list[wr.ProgressStep] = []
    for stage in ProgressStage:
        state = latest.get(stage)
        mapped: Literal["pending", "running", "done", "skipped"]
        if state is None:
            mapped = "skipped" if finished else "pending"
        else:
            mapped = _STEP_STATE.get(state, "pending")
            if finished and mapped == "running":
                mapped = "done"
        steps.append(wr.ProgressStep(id=_STEP_IDS[stage], label=PROGRESS_LABELS[stage], state=mapped))
    return steps


_VALIDATION: dict[CitationValidationStatus, Literal["verified", "weak_support", "failed"]] = {
    CitationValidationStatus.valid: "verified",
    CitationValidationStatus.weak_support: "weak_support",
    CitationValidationStatus.invalid: "failed",
}
_CITATION_KIND: dict[EvidenceKind, Literal["filing_text", "xbrl_fact", "calculation_input"]] = {
    EvidenceKind.chunk: "filing_text",
    EvidenceKind.fact: "xbrl_fact",
    EvidenceKind.calculation: "calculation_input",
}


def citation(item: Citation, section_by_chunk: dict[UUID, UUID]) -> wr.Citation | None:
    """A validated backend citation in the public shape; catalogue citations have no filing."""
    kind = _CITATION_KIND.get(item.kind)
    form = form_code(item.form)
    if kind is None or form is None or item.accession_number is None or item.filing_date is None:
        return None
    label_text = item.section_title or (item.section_code.replace("_", " ") if item.section_code else None) or "Filing"
    page = int(item.page_hint) if item.page_hint and item.page_hint.isdigit() and int(item.page_hint) > 0 else None
    section_uuid = section_by_chunk.get(item.chunk_id) if item.chunk_id else None
    return wr.Citation(
        label=f"E{item.citation_no}" if item.citation_no <= 999 else item.evidence_label,
        kind=kind,
        cik=item.issuer.cik,
        issuer_name=clip(item.issuer.name, 200) or item.issuer.cik,
        form=form,
        accession=item.accession_number,
        filing_date=item.filing_date,
        period_end=item.report_period_end,
        locator=wr.CitationLocator(
            section_id=str(section_uuid) if section_uuid else None,
            chunk_id=str(item.chunk_id) if item.chunk_id else None,
            page_hint=page,
            label=clip(label_text, 200) or "Filing",
        ),
        excerpt=clip(item.quote_excerpt, 1500),
        artifact_sha256=None,
        sec_document_url=item.sec_document_url,
        sec_index_url=item.sec_filing_index_url,
        validation=_VALIDATION[item.validation.status],
        co_registrants=[clip(j.name, 200) or j.cik for j in item.joint_filers],
    )


_MARKER = re.compile(r"\[(\d{1,3})\]")
_GENERIC_FACTS_MISSING = WARNING_TEXTS[WarningCode.FACTS_MISSING]
_SECTION_KINDS: dict[str, Literal["fact", "calculation", "interpretation", "missing_evidence"]] = {
    "source facts": "fact",
    "calculated metrics": "calculation",
    "interpretation": "interpretation",
    "limitations": "missing_evidence",
}
_HEADING = re.compile(r"^\*\*(.+?)\*\*$")


def _plain(text: str) -> str:
    text = re.sub(r"(?<!\w)[*_`]+|[*_`]+(?!\w)", "", text)
    return " ".join(text.split())


def answer_parts(
    markdown: str | None, disclaimer: str
) -> tuple[list[tuple[Literal["fact", "calculation", "interpretation", "missing_evidence"], str]], list[str]]:
    """Statements by section of the agent's answer Markdown (``cii.agents.answer.compose_completed``).

    The agent writes up to four labelled parts — Source facts, Calculated metrics, Interpretation
    and Limitations — after optional ``> Note:`` policy notes and before the disclaimer. The part a
    statement sits in *is* its evidence class; nothing is re-classified here. Returns the
    statements and the policy notes; the disclaimer and the interpretation label are dropped (they
    have their own fields).
    """
    statements: list[tuple[Literal["fact", "calculation", "interpretation", "missing_evidence"], str]] = []
    notes: list[str] = []
    current: Literal["fact", "calculation", "interpretation", "missing_evidence"] | None = None
    skip = {_plain(disclaimer), _plain(f"_{disclaimer}_")}
    for raw in (markdown or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith(">"):
            note_text = _plain(line.lstrip("> ").removeprefix("Note:").strip())
            if note_text:
                notes.append(note_text)
            continue
        heading = _HEADING.fullmatch(line)
        if heading:
            current = _SECTION_KINDS.get(heading.group(1).strip().lower(), current)
            continue
        text = _plain(line[2:] if line.startswith(("- ", "* ")) else line)
        if not text or text in skip or text.startswith("Model interpretation of the cited facts"):
            continue
        if current is None:
            current = "interpretation"  # text outside any labelled part is never shown as a fact
        statements.append((current, text))
    return statements, notes


_PERIOD_LABEL = re.compile(r"\b(?:Q[1-4]\s*)?FY\s?\d{4}\b|\b(?:19|20)\d{2}\b", re.IGNORECASE)
_FIGURE = re.compile(r"\d")


def _has_figure(text: str) -> bool:
    """Whether ``text`` states a number other than a year or a fiscal-period label."""
    return bool(_FIGURE.search(_PERIOD_LABEL.sub(" ", text)))


def answer_blocks(
    envelope: AnswerEnvelope,
    labels: dict[int, str],
    calculation_ids: dict[str, str],
    cik_by_issuer: dict[UUID, str],
    *,
    calculation_by_citation: Mapping[int, str] | None = None,
) -> tuple[list[wr.AnswerBlock], list[str]]:
    """Typed statements of the answer, plus its policy notes.

    ``labels`` maps the Markdown's ``[n]`` markers to public citation labels; a fact whose marker has
    no public citation keeps the statement with no label, which the UI shows as unverified.
    ``calculation_ids`` maps the opening of a deterministic engine line ("<metric>, <issuer>,
    <period>:") to the id of its engine result. A model-written sentence in the calculated part
    points at the calculation its own ``[n]`` marker cites (``calculation_by_citation``: citation
    number to calculation id; the critic has already checked its figures against that evidence).
    A statement with a figure that cites several calculations carries them all in
    ``calculation_ids`` and no ``calculation_id``; the UI shows it as calculated only if every one was
    computed. A statement that resolves to no calculation keeps no id and the UI shows it as
    unverified. Missing-data and conflict warnings are added as ``missing_evidence``
    and ``contradiction`` statements.
    """
    by_citation = calculation_by_citation or {}
    if envelope.status is not RunStatus.completed:
        # Abstentions, clarifications and refusals carry a fixed template, not model text: only its
        # "What is missing" statements become blocks; the rest is the abstention (see ``abstention``).
        _lead, missing, _hints = template_parts(envelope.answer_markdown, envelope.disclaimer)
        return [wr.AnswerBlock(kind="missing_evidence", text=clip(t, 2000) or t) for t in missing], []
    statements, notes = answer_parts(envelope.answer_markdown, envelope.disclaimer)
    blocks: list[wr.AnswerBlock] = []
    for kind, sentence in statements:
        numbers = [int(n) for n in _MARKER.findall(sentence)]
        text = _MARKER.sub("", sentence)
        text = re.sub(r"\s+([.,;:])", r"\1", text).strip()
        if not text:
            continue
        cited = [labels[n] for n in dict.fromkeys(numbers) if n in labels]
        calculation_id = None
        linked: list[str] = []
        if kind == "calculation":
            calculation_id = next((cid for prefix, cid in calculation_ids.items() if text.startswith(prefix)), None)
            if calculation_id is not None:
                linked = [calculation_id]
            elif _has_figure(text):
                # A model sentence states a calculated value only if it carries a figure: "Eastman's
                # net income for fiscal year 2025 is not provided in the evidence [3]" citing another
                # issuer's calculation was shown with that calculation's value (live acceptance
                # 2026-11-30, L05). Without a figure it keeps no id and the UI shows it as unverified.
                # A sentence comparing issuers or metrics cites one calculation each ("Dow's revenue was
                # USD 39,968.0 million and Eastman's USD 8,752.0 million [1][2]", live 2026-12-02): it
                # carries all of them (contract 1.3.0) and the UI checks every one; ``calculation_id``
                # stays for a statement that cites exactly one.
                linked = list(dict.fromkeys(by_citation[n] for n in numbers if n in by_citation))
                calculation_id = linked[0] if len(linked) == 1 else None
        blocks.append(
            wr.AnswerBlock(
                kind=kind,
                text=clip(text, 2000) or text,
                citation_labels=cited if kind != "interpretation" else [],
                calculation_id=calculation_id,
                calculation_ids=linked[:12],
            )
        )
    # Issuers whose missing metric the Limitations already state, specifically: an engine line for a
    # result without a value ("<metric>, <issuer>, <period>: not available: ..."). The engine's generic
    # FACTS_MISSING warning ("Reported XBRL values needed for this metric are not available ...") then
    # adds nothing but a second, vaguer card that names no metric (live acceptance 2026-12-02, Dow).
    issuer_by_calc = {str(r.calc_id): r.issuer_id for r in envelope.calculations}
    specific = {
        cik_by_issuer.get(issuer_by_calc.get(cid))  # type: ignore[arg-type]
        for kind, sentence in statements
        if kind == "missing_evidence"
        for prefix, cid in calculation_ids.items()
        if sentence.startswith(prefix)
    } - {None}
    stated: set[tuple[str, str, str | None]] = set()
    for warning in envelope.warnings:
        code = warning.code.value.upper()
        cik = cik_by_issuer.get(warning.issuer_id) if warning.issuer_id else None
        if warning.code is WarningCode.FACTS_MISSING and warning.message == _GENERIC_FACTS_MISSING and cik in specific:
            continue
        warning_kind: Literal["contradiction", "missing_evidence"] | None = (
            "contradiction" if code.endswith("CONFLICT") or "CONFLICTING" in code
            else "missing_evidence" if "MISSING" in code
            else None
        )
        if warning_kind is None:
            continue
        text = clip(warning.message, 2000) or code
        if (warning_kind, text, cik) in stated:
            continue  # the engine warns once per missing input: one statement per issuer is enough
        stated.add((warning_kind, text, cik))
        blocks.append(wr.AnswerBlock(kind=warning_kind, text=text, cik=cik))
    return blocks, notes


def freshness(item: IssuerFreshness) -> wr.IssuerFreshness:
    return wr.IssuerFreshness(
        cik=item.issuer.cik,
        issuer_name=clip(item.issuer.name, 200) or item.issuer.cik,
        availability_checked_at=item.last_success_at,
        latest_filing_date=item.latest_filing_date,
        stale=item.is_stale,
    )


def template_parts(markdown: str | None, disclaimer: str) -> tuple[str | None, list[str], list[str]]:
    """The fixed abstention template of ``cii.agents.answer`` (never model text), split into its
    lead message, its "What is missing" statements and its suggestions ("What is available" and
    the closing advice)."""
    lead: str | None = None
    missing: list[str] = []
    suggestions: list[str] = []
    skip = {_plain(disclaimer), _plain(f"_{disclaimer}_")}
    for raw in (markdown or "").splitlines():
        text = _plain(raw.strip())
        if not text or text in skip:
            continue
        if text.lower().startswith("what is missing"):
            missing.append(text)
        elif text.lower().startswith("what is available") or lead is not None:
            suggestions.append(text)
        else:
            lead = text
    return lead, missing, suggestions


def abstention(envelope: AnswerEnvelope) -> wr.Abstention | None:
    refusal = envelope.refusal
    if envelope.status is RunStatus.refused and refusal is not None:
        reason: Literal["insufficient_evidence", "no_research_ready_issuer", "policy_refusal", "out_of_scope"] = (
            "out_of_scope" if refusal.decision is PolicyDecision.refuse_out_of_domain else "policy_refusal"
        )
        return wr.Abstention(reason=reason, message=clip(refusal.message, 500) or "Refused.", suggestions=[clip(refusal.suggestion, 300) or ""] if refusal.suggestion else [])
    if envelope.status in (RunStatus.abstained, RunStatus.needs_clarification):
        scope = refusal is not None and "scope" in refusal.template_key
        lead, _missing, hints = template_parts(envelope.answer_markdown, envelope.disclaimer)
        message = (refusal.message if refusal else None) or lead or "The filings in scope do not contain enough evidence to answer."
        suggestions = ([refusal.suggestion] if refusal and refusal.suggestion else []) + hints
        return wr.Abstention(
            reason="no_research_ready_issuer" if scope else "insufficient_evidence",
            message=clip(message, 500) or "Insufficient evidence.",
            suggestions=[clip(item, 300) or item for item in suggestions[:5]],
        )
    return None


def outcome(envelope: AnswerEnvelope, citations: Sequence[wr.Citation]) -> Literal["answered", "partial", "abstained", "refused"]:
    if envelope.status is RunStatus.refused:
        return "refused"
    if envelope.status in (RunStatus.abstained, RunStatus.needs_clarification):
        return "abstained"
    weak = any(c.validation != "verified" for c in citations)
    return "partial" if weak else "answered"


def failure_error(envelope: AnswerEnvelope, request_id: str | None) -> wc.ErrorBody:
    code = {
        RunStatus.timed_out: "GRAPH_DEADLINE_EXCEEDED",
        RunStatus.budget_exhausted: "GRAPH_BUDGET_EXHAUSTED",
    }.get(envelope.status, "RESEARCH_FAILED")
    message = {
        RunStatus.timed_out: "The research run took too long and was stopped. Please try a narrower question.",
        RunStatus.budget_exhausted: "The research run reached its step budget before it could answer.",
    }.get(envelope.status, "The research run could not be completed. Please try again later.")
    return wc.ErrorBody(code=code, message=message, retryable=True, request_id=request_id)


def interpretation_notice(blocks: Sequence[wr.AnswerBlock]) -> str | None:
    if any(b.kind == "interpretation" for b in blocks):
        return "Statements marked as interpretation were written by the Qwen3-8B language model operated by IIT and are not filing facts."
    return None


def safe_trace_id(value: str | None, fallback: str) -> str:
    if value and re.fullmatch(r"[A-Za-z0-9_\-]{8,64}", value):
        return value
    return fallback


def context(
    *,
    cap: int,
    requested: Sequence[str],
    effective: Sequence[str],
    names: dict[str, str],
    ready: dict[str, bool],
    known: set[str],
) -> wr.ResearchContext:
    effective_list = list(dict.fromkeys(effective))
    requested_list = list(dict.fromkeys(requested))
    excluded: list[wr.ContextExclusion] = []
    for cik in requested_list:
        if cik in effective_list:
            continue
        reason: Literal["not_research_ready", "cap_reached", "not_found", "outside_scope"]
        if cik not in known:
            reason = "not_found"
        elif not ready.get(cik, False):
            reason = "not_research_ready"
        elif len(effective_list) >= cap:
            reason = "cap_reached"
        else:
            reason = "outside_scope"
        excluded.append(wr.ContextExclusion(cik=cik, name=clip(names.get(cik, cik), 200) or cik, reason=reason))
    return wr.ResearchContext(
        cap=cap,
        effective=effective_list,
        user_selected=requested_list,
        added_by_recency=[c for c in effective_list if c not in requested_list],
        excluded=excluded,
    )

