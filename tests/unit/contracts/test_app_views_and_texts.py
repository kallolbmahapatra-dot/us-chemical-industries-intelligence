"""App-service views, user-facing texts and SEC link validation (F §2.10; J §5-§8; K T-08)."""

from __future__ import annotations

import re
import string
from datetime import date
from typing import Any

import pytest
from pydantic import ValidationError

from cii.contracts import CONTRACT_VERSION, app_views
from cii.contracts.agent import QueryFilters as AgentQueryFilters
from cii.contracts.app_views import (
    PROGRESS_LABELS,
    ArtifactView,
    CatalogueSearch,
    ComponentStatus,
    FilingSearch,
    JobRef,
    MetricSummary,
    Page,
    PreflightCheckResult,
    PreflightReport,
    ProgressEvent,
    ProgressStage,
    QueryFilters,
    QueryRunSummary,
    ServiceMode,
    SessionState,
    SystemStatus,
)
from cii.contracts.enums import (
    AvailabilityReason,
    IndustryClassification,
    PublishedTier,
    WarningCode,
)
from cii.contracts.issuer import CatalogueEntry
from cii.contracts.jobs import JobRef as JobsJobRef
from cii.contracts.sec_links import is_valid_archive_url
from cii.contracts.warning_texts import (
    AVAILABILITY_REASON_TEXTS,
    WARNING_CATEGORY,
    WARNING_SEVERITY,
    WARNING_TEXTS,
    reason_text,
    warning,
)
from tests.unit.contracts.builders import (
    ACCESSION,
    CIK_A,
    DOC_URL,
    INDEX_URL,
    NOW,
    SHA,
    U1,
    issuer_ref,
)
from tests.unit.contracts.spec_readers import contract_models, read
from tests.unit.contracts.test_issuer_availability import _entry

# Field names of the models the Streamlit UI already consumes, in declaration order, as they are
# on origin/claude/clever-noether-d0dzb6 (6398000). The JSON the UI reads and writes depends on
# exactly these names; enum member names differ (lower case here), enum values do not.
UI_FIELDS: dict[str, list[str]] = {
    "DataWarning": ["code", "message", "issuer_id", "details"],
    "IssuerFreshness": [
        "issuer", "latest_filing_form", "latest_filing_date", "last_success_at", "is_stale",
    ],
    "RefusalInfo": ["decision", "template_key", "message", "suggestion"],
    "AnswerEnvelope": [
        "query_run_id", "status", "answer_markdown", "citations", "calculations", "warnings",
        "freshness", "refusal", "disclaimer", "trace_id",
    ],
    "CatalogueSearch": [
        "text", "classifications", "business_categories", "include_foreign_domiciled", "tiers",
        "include_inactive", "readiness", "page", "page_size",
    ],
    "Page": ["items", "total", "page", "page_size"],
    "EligibilitySummary": [
        "classification", "business_category", "decision_basis", "rules_version", "rationale",
        "decided_by", "decided_at", "reason_codes",
    ],
    "AvailabilitySummary": [
        "check_time", "window_start_date", "window_end_date", "expected_coverage_status",
        "expected_next_form", "expected_period_end", "statutory_due", "adjusted_due",
        "operational_due", "primary_download_status", "companyfacts_status",
        "period_consistency_status", "unit_consistency_status",
    ],
    "IssuerProfile": [
        "entry", "former_names", "ticker_observations", "sic_observations", "filer_category",
        "fiscal_year_end_mmdd", "business_address_country", "eligibility", "availability",
        "indexed_filings", "indexed_document_count",
    ],
    "QueryFilters": [
        "filing_date_from", "filing_date_to", "fiscal_years", "include_amendments", "form_families",
    ],
    "SessionState": [
        "session_id", "status", "selected_issuer_ids", "filters", "created_at", "last_active_at",
    ],
    "JobRef": ["job_id", "job_type", "status", "enqueued_at", "deduplicated"],
    "ProgressEvent": ["stage", "state", "detail", "elapsed_ms"],
    "QueryRunSummary": [
        "query_run_id", "question", "asked_at", "status", "trace_id", "scope", "citation_count",
        "calculation_count", "warning_count",
    ],
    "MetricSummary": [
        "metric_id", "name", "definition", "formula", "unit", "display", "basis",
        "not_equivalent_to",
    ],
    "ArtifactView": [
        "artifact_type", "document_name", "sha256_prefix", "size_bytes", "revision", "status",
    ],
    "FilingLineageView": [
        "filing", "issuer", "form_family", "is_amendment", "fiscal_year", "fetch_status",
        "parse_status", "validate_status", "index_status", "artifacts", "section_count",
        "chunk_count", "in_serving_index",
    ],
    "FilingSearch": [
        "issuer_ids", "form_families", "fiscal_years", "accession", "page", "page_size",
    ],
    "ComponentStatus": ["component", "label", "state", "detail", "checked_at"],
    "SystemStatus": [
        "mode", "components", "chat_available", "chat_unavailable_reason", "calculations_available",
        "catalogue_as_of", "contract_version",
    ],
    "CalculationRequest": ["metric_id", "issuer_id", "period", "selection_policy", "params"],
    "CalculationResult": [
        "calc_id", "calc_key", "metric_id", "issuer_id", "period_basis", "period_label", "value",
        "unit", "status", "warnings", "trace", "citations", "reasons",  # reasons: 2.2.0
    ],
    "ComparisonRequest": ["metric_ids", "issuer_ids", "period", "alignment"],
    "ComparisonResult": ["cells", "alignment_notes", "non_comparability"],
    "CitationValidation": ["status", "checks", "errors", "support"],
    "Citation": [
        "citation_no", "evidence_label", "kind", "issuer", "accession_number", "form",
        "filing_date", "report_period_end", "section_code", "section_title", "sec_document_url",
        "sec_filing_index_url", "anchor_id", "page_hint", "quote_excerpt", "chunk_id", "fact_id",
        "calc_id", "catalogue_checked_at", "joint_filers", "validation",
    ],
    "PeriodSpec": ["kind", "fiscal_year", "fiscal_quarter", "as_of"],
    "FilingRef": [
        "filing_id", "accession_number", "form", "filing_date", "report_date", "archive_cik",
        "sec_primary_document_url", "sec_filing_index_url", "joint_filers",
    ],
    "IssuerRef": ["issuer_id", "cik", "name"],
}  # fmt: skip


@pytest.mark.parametrize("name", sorted(UI_FIELDS))
def test_models_the_ui_consumes_keep_their_field_names(name: str) -> None:
    assert list(contract_models()[name].model_fields) == UI_FIELDS[name]


def test_ui_only_demo_notice_is_not_part_of_the_contracts() -> None:
    assert "DemoNotice" not in contract_models()
    assert not hasattr(app_views, "DemoNotice")


def test_re_exports_are_the_same_classes() -> None:
    assert QueryFilters is AgentQueryFilters
    assert JobRef is JobsJobRef


# --- views -------------------------------------------------------------------------------------


def test_catalogue_search_defaults_follow_j() -> None:
    search = CatalogueSearch()
    assert search.classifications == [IndustryClassification.core, IndustryClassification.adjacent]
    assert search.tiers == [PublishedTier.A, PublishedTier.B]
    assert (search.include_foreign_domiciled, search.include_inactive) == (False, False)
    assert (search.page, search.page_size) == (1, 50)
    assert search.text is None and search.business_categories == [] and search.readiness == []
    assert CatalogueSearch().tiers is not search.tiers
    for bad in ({"text": "x" * 101}, {"page": 0}, {"page_size": 201}, {"readiness": ["ready"]},
                {"tiers": ["D"]}):  # fmt: skip
        with pytest.raises(ValidationError):
            CatalogueSearch(**bad)


def test_page_is_generic_over_its_items() -> None:
    page = Page[CatalogueEntry](items=[_entry()], total=1, page=1, page_size=50)
    assert isinstance(page.items[0], CatalogueEntry)
    assert page.model_dump(mode="json")["items"][0]["issuer"]["cik"] == CIK_A
    with pytest.raises(ValidationError):
        Page[CatalogueEntry](items=[{"not": "an entry"}], total=1, page=1, page_size=50)
    with pytest.raises(ValidationError):
        Page[int](items=[1], total=-1, page=1, page_size=1)


def test_session_state_selection_is_capped_at_five() -> None:
    values: dict[str, Any] = {
        "session_id": U1,
        "status": "active",
        "selected_issuer_ids": [U1] * 5,
        "filters": QueryFilters(),
        "created_at": NOW,
        "last_active_at": NOW,
    }
    assert len(SessionState(**values).selected_issuer_ids) == 5
    with pytest.raises(ValidationError):
        SessionState(**{**values, "selected_issuer_ids": [U1] * 6})  # chat_session CHECK, D-35
    with pytest.raises(ValidationError):
        SessionState(**{**values, "status": "archived"})


def test_service_mode_and_progress_stages() -> None:
    assert [mode.value for mode in ServiceMode] == ["demo", "live"]
    assert [stage.value for stage in ProgressStage] == [
        "checking_scope",
        "planning",
        "retrieving_evidence",
        "calculating",
        "writing",
        "verifying_citations",
    ]
    assert all(stage.name == stage.value for stage in ProgressStage)
    assert set(PROGRESS_LABELS) == set(ProgressStage)
    event = ProgressEvent(stage="planning", state="started", elapsed_ms=12)
    assert event.stage is ProgressStage.planning and event.detail is None
    for bad in (
        {"state": "running"},
        {"elapsed_ms": -1},
        {"detail": "x" * 201},
        {"stage": "thinking"},
    ):
        with pytest.raises(ValidationError):
            ProgressEvent(**{**event.model_dump(), **bad})


def test_remaining_ui_views() -> None:
    summary = QueryRunSummary(
        query_run_id=U1,
        question="What are the main risks?",
        asked_at=NOW,
        status="completed",
        trace_id=None,
        scope=[issuer_ref()],
        citation_count=3,
        calculation_count=0,
        warning_count=1,
    )
    with pytest.raises(ValidationError):
        QueryRunSummary(**{**summary.model_dump(), "question": "x" * 2001})
    metric = MetricSummary(
        metric_id="current_ratio",
        name="Current ratio",
        definition="AssetsCurrent / LiabilitiesCurrent",
        formula="ca / cl",
        unit="ratio",
        display="ratio",
        basis="INSTANT",
        not_equivalent_to=[],
    )
    with pytest.raises(ValidationError):
        MetricSummary(**{**metric.model_dump(), "basis": "YTD"})
    artifact = ArtifactView(
        artifact_type="primary_document",
        document_name="dow-20251231.htm",
        sha256_prefix=SHA[:12],
        size_bytes=1024,
        revision=1,
        status="verified",
    )
    with pytest.raises(ValidationError):
        ArtifactView(
            **{**artifact.model_dump(), "sha256_prefix": SHA}
        )  # full hashes are admin-only
    assert (
        FilingSearch().page_size == 50 and FilingSearch(accession=ACCESSION).accession == ACCESSION
    )
    status = SystemStatus(
        mode="live",
        components=[
            ComponentStatus(
                component="database",
                label="PostgreSQL",
                state="available",
                detail="ok",
                checked_at=NOW,
            )
        ],
        chat_available=True,
        calculations_available=True,
        catalogue_as_of=None,
        contract_version=CONTRACT_VERSION,
    )
    assert status.mode is ServiceMode.live and status.chat_unavailable_reason is None
    with pytest.raises(ValidationError):
        ComponentStatus(
            component="cache", label="x", state="available", detail="d", checked_at=None
        )


def test_preflight_report_mirrors_the_preflight_run_row() -> None:
    report = PreflightReport(
        preflight_id=U1,
        spec_version="integration_preflight.v1.1",
        environment="dev",
        started_at=NOW,
        finished_at=None,
        status="running",
        results={
            "P-PG-01": PreflightCheckResult(
                outcome="passed", measurements={"server_version": "16.4"}
            ),
            "P-CHAT-07": {"outcome": "not_supported"},
        },
        capabilities={"embeddings": {"dimension": 384}},
        config_hash=SHA,
        report_artifact_id=None,
    )
    assert report.results["P-CHAT-07"].measurements == {}
    assert report.capabilities.embeddings.dimension == 384
    with pytest.raises(ValidationError):
        PreflightCheckResult(outcome="unknown")  # every check ends passed, failed or not_supported
    with pytest.raises(ValidationError):
        PreflightReport(**{**report.model_dump(), "status": "succeeded"})


# --- warning texts (J §6) ----------------------------------------------------------------------


def _j6_rows() -> dict[str, str]:
    section = read("J_UI_INFORMATION_ARCHITECTURE.md").split(
        "## 6. Warning and status catalogue", 1
    )[1]
    section = section.split("\n## 7.", 1)[0]
    texts: dict[str, str] = {}
    for line in section.splitlines():
        cells = [cell.strip() for cell in line.split("|")]
        if len(cells) < 4 or not cells[1].startswith("`"):
            continue
        for code in re.findall(r"`([A-Z][A-Z0-9_]+)`", cells[1]):
            texts[code] = cells[2]
    return texts


def test_warning_texts_are_the_j6_catalogue_verbatim() -> None:
    documented = _j6_rows()
    assert set(documented) == {code.value for code in WarningCode}
    assert set(WARNING_TEXTS) == set(WarningCode)
    for code, text in WARNING_TEXTS.items():
        assert text == documented[code.value], code
    assert WARNING_TEXTS[WarningCode.TAG_SWITCH] == WARNING_TEXTS[WarningCode.CONCEPT_VARIANT_USED]


def test_every_warning_has_a_severity_a_category_and_a_bounded_text() -> None:
    assert set(WARNING_SEVERITY) == set(WARNING_CATEGORY) == set(WarningCode)
    assert set(WARNING_SEVERITY.values()) == {"info", "caution", "critical"}
    for text in WARNING_TEXTS.values():
        assert len(text) <= 300 and text.endswith(".")


def test_warning_builder_fills_placeholders_from_details() -> None:
    built = warning(WarningCode.AMENDMENT_EVIDENCE, issuer_id=U1, form="10-K/A")
    assert built.message == "Part of this answer relies on an amended filing (10-K/A)."
    assert built.code is WarningCode.AMENDMENT_EVIDENCE and built.issuer_id == U1
    assert built.details == {"form": "10-K/A"}
    # A missing or None detail reads "not stated" instead of raising or leaving a placeholder.
    assert "not stated" in warning(WarningCode.OVERDUE_FILING).message
    assert "not stated" in warning(WarningCode.OVERDUE_FILING, due_date=None).message
    assert "2026-03-12" in warning(WarningCode.OVERDUE_FILING, due_date="2026-03-12").message
    for code in WarningCode:
        message = warning(code).message
        assert "{" not in message and len(message) <= 300
    placeholders = {
        name
        for text in WARNING_TEXTS.values()
        for _, name, _, _ in string.Formatter().parse(text)
        if name
    }
    assert placeholders == {"due_date", "form", "policy", "dates", "jurisdiction", "tag"}
    assert len(warning(WarningCode.FOREIGN_DOMICILE, jurisdiction="x" * 400).message) == 300


def test_availability_reason_texts_cover_every_reason() -> None:
    assert set(AVAILABILITY_REASON_TEXTS) == set(AvailabilityReason)
    for reason in AvailabilityReason:
        text = reason_text(reason)
        assert text.endswith(".") and "{" not in text and len(text) <= 300


# --- SEC link validation -----------------------------------------------------------------------


def test_valid_archive_urls() -> None:
    assert is_valid_archive_url(DOC_URL, accession=ACCESSION)
    assert is_valid_archive_url(DOC_URL, accession=ACCESSION, cik=CIK_A)
    assert is_valid_archive_url(DOC_URL, accession=ACCESSION, cik="29915")
    assert is_valid_archive_url(DOC_URL + "#item1a", accession=ACCESSION, cik=CIK_A)
    assert is_valid_archive_url(INDEX_URL, accession=ACCESSION, cik=CIK_A)


@pytest.mark.parametrize(
    "url",
    [
        None,
        "",
        DOC_URL.replace("https://", "http://"),
        DOC_URL.replace("www.sec.gov", "www.sec.gov.evil.example"),
        DOC_URL.replace("www.sec.gov", "data.sec.gov"),
        DOC_URL.replace("www.sec.gov", "user:pw@www.sec.gov"),
        DOC_URL.replace("www.sec.gov", "www.sec.gov:8443"),
        DOC_URL.replace("www.sec.gov", "www.sec.gov:notaport"),
        DOC_URL + "?redirect=https://evil.example",
        DOC_URL + "#<script>",
        DOC_URL.replace("/29915/", "/0029915/"),  # the Archive path uses cik_int
        DOC_URL.replace("/29915/", "/1193125/"),  # another CIK (e.g. the filing agent)
        DOC_URL.replace("000119312526352325", "000119312526352326"),  # another accession
        DOC_URL.replace("dow-20251231.htm", "../../../etc/passwd"),
        DOC_URL.replace("dow-20251231.htm", "sub/dow.htm"),
        DOC_URL.replace("dow-20251231.htm", ""),
        DOC_URL.replace("/Archives/edgar/data/", "/cgi-bin/browse-edgar/"),
        "https://www.sec.gov/Archives/edgar/data/29915/",
        "not a url",
    ],
)
def test_invalid_archive_urls(url: str | None) -> None:
    assert not is_valid_archive_url(url, accession=ACCESSION, cik=CIK_A)


def test_archive_url_needs_an_accession_and_a_matching_cik() -> None:
    assert not is_valid_archive_url(DOC_URL, accession=None)
    assert not is_valid_archive_url(DOC_URL, accession="")
    assert not is_valid_archive_url(DOC_URL, accession=ACCESSION, cik="0001193125")
    assert not is_valid_archive_url(DOC_URL, accession=ACCESSION, cik="not-a-cik")
    assert date(2026, 11, 25) == NOW.date()
