"""Phase 3 acceptance: the Streamlit UI's API client against the real, composed backend.

Each test drives one user journey of the integration brief through ``CiiApiClient`` (the only way
the UI reaches the backend) over real HTTP/JSON into the FastAPI application built by the
production composition root, with only the providers faked (``tests/integration_app/harness.py``).
Every raw response body is also validated against the canonical OpenAPI document
(``docs/api/cii-api-v1.yaml``), which is what ADR-0018 requires of the backend.
"""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

from api_contract.models import (
    ComparisonRequest,
    FilingFilters,
    IssuerFilters,
    PeriodSelector,
    ResearchRequest,
    SeriesRequest,
)
from api_contract.routes import BASE_PATH, BY_ID, OPERATIONS, SESSION_HEADER
from app.api.client import VisitorSession
from app.api.errors import (
    ApiAdvisoryRequiredError,
    ApiNotFoundError,
    ApiSessionExpiredError,
    ApiValidationError,
)
from app.domain.answer_audit import audit_answer
from tests.e2e_offline.scenario import CHUNKER_ID, CIK, HMAC_KEY, QUESTION, TENK
from tests.integration_app.harness import FullStack, full_stack
from tests.integration_app.second_issuer import CIK2, NAME2, TENK2
from tests.ui_support import REPO_ROOT

YAML_PATH = REPO_ROOT / "docs" / "api" / "cii-api-v1.yaml"


@pytest.fixture(scope="module")
def contract() -> dict[str, Any]:
    return yaml.safe_load(YAML_PATH.read_text(encoding="utf-8"))


def _validator(doc: dict[str, Any], name: str) -> jsonschema.Draft202012Validator:
    root = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$ref": f"#/components/schemas/{name}",
        "components": doc["components"],
    }
    return jsonschema.Draft202012Validator(root)


def _operation_of(path: str, method: str) -> str | None:
    relative = path.removeprefix(BASE_PATH)
    for op in OPERATIONS:
        if op.method != method:
            continue
        parts, actual = op.path.strip("/").split("/"), relative.strip("/").split("/")
        if len(parts) == len(actual) and all(p.startswith("{") or p == a for p, a in zip(parts, actual, strict=True)):
            return op.operation_id
    return None


def assert_conforms(stack: FullStack, doc: dict[str, Any]) -> set[str]:
    """Every response the UI received so far satisfies the documented schema; returns op ids seen."""
    seen: set[str] = set()
    for request, response in zip(stack.transport.requests, stack.transport.responses, strict=True):
        op_id = _operation_of(request.url.path, request.method)
        assert op_id is not None, request.url.path
        body = json.loads(response.content)
        if response.status_code >= 400:
            name = "ErrorEnvelope"
        else:
            op = BY_ID[op_id]
            name = op.response.__name__
            if op_id == "submitResearchQuery" and response.status_code == 200:
                name = "QueryStateResponse"
            seen.add(op_id)
        errors = list(_validator(doc, name).iter_errors(body))
        assert not errors, (op_id, response.status_code, [e.message[:200] for e in errors[:3]])
    return seen


# --- Workflow 1: open the application -------------------------------------------------------------


def test_workflow_1_open_application_without_login(tmp_path: Path, contract: dict[str, Any]) -> None:
    with full_stack(tmp_path) as stack:
        client = stack.client
        health = client.get_health().data
        assert health.status == "ok" and health.api_version == "1.4.0"
        caps = client.get_capabilities().data
        assert caps.service_mode == "live" and caps.max_research_ready_issuers == 12
        assert caps.max_selected_issuers == 5 and caps.question_max_chars == 2000
        assert [m.id for m in caps.research_modes] == ["filing_research"] and caps.research_modes[0].available
        advisory = client.get_advisory().data
        assert advisory.status == "draft" and advisory.retention_verified is False
        assert advisory.version == caps.advisory_version and advisory.processors and advisory.sections
        # No login: an anonymous session, then explicit acceptance of the advisory version in force.
        visitor = VisitorSession()
        client.ensure_session(visitor)
        assert visitor.session_id and visitor.accepted_version is None
        client.accept_advisory(visitor, advisory.version)
        assert visitor.accepted_version == advisory.version
        status = client.get_system_status().data
        ids = {c.id for c in status.components}
        assert {"api", "postgres", "iit_chat", "iit_embeddings", "qdrant", "object_storage", "sec_edgar"} <= ids
        api = next(c for c in status.components if c.id == "api")
        assert api.state == "ok"
        assert status.embeddings.dimensions == 384 and status.embeddings.model == "bge-small-en-v1.5"
        dashboard = client.get_dashboard().data
        assert dashboard.catalogue.total_discovered.value == 1 and dashboard.catalogue.research_ready.value == 1
        # the company universe step by step: eligible -> ingested (a filing parsed) -> searchable
        counts = dashboard.catalogue
        assert (counts.eligible.value, counts.ingested.value, counts.searchable.value) == (1, 1, 1)
        assert dashboard.research_activity.queries.availability.value == "unavailable"  # never shown as 0
        assert dashboard.latest_filings[0].accession == "0009990001-26-000050"
        assert_conforms(stack, contract)
        # The bearer token never travels in a URL (ADR-0018).
        assert all(visitor.session_id not in str(r.url) for r in stack.transport.requests)
        accept = [r for r in stack.transport.requests if r.url.path.endswith("/advisory-acceptance")]
        assert accept and accept[0].url.path == f"{BASE_PATH}/sessions/current/advisory-acceptance"
        assert accept[0].headers[SESSION_HEADER] == visitor.session_id


# --- Workflow 2: issuer selection -----------------------------------------------------------------


def test_the_dashboard_counts_every_discovered_issuer_not_only_the_public_ones(tmp_path: Path) -> None:
    """Discovered -> eligible -> ingested -> searchable: an excluded issuer was still discovered."""
    from cii.contracts.enums import BusinessCategory, IndustryClassification
    from cii.contracts.issuer import EvidenceRef, ManualDecisionCommand
    from tests.integration_app.second_issuer import CIK2, ISSUER2_ID

    with full_stack(tmp_path, two_issuers=True) as stack:
        before = stack.client.get_dashboard().data.catalogue
        assert (before.total_discovered.value, before.eligible.value, before.searchable.value) == (2, 2, 2)
        # "latest catalogue refresh" is the latest successful availability check, never "never" with data
        checked = [i.last_availability_check_at for i in stack.client.list_all_issuers() if i.last_availability_check_at]
        assert checked and before.last_refresh_at == max(checked)
        stack.app.eligibility.record_manual_decision(
            ManualDecisionCommand(
                issuer_id=ISSUER2_ID,
                classification=IndustryClassification.excluded,
                business_category=BusinessCategory.diversified_limited_chemical,
                rationale="Its annual report describes a business that is not chemical.",
                evidence=[EvidenceRef(kind="reviewer_note", note="synthetic 10-K, Item 1")],
                reviewer="test",
            )
        )
        after = stack.new_client().get_dashboard().data.catalogue
        # the excluded issuer leaves every public page and the eligible count, but it was discovered
        assert after.total_discovered.value == 2
        assert (after.eligible.value, after.ingested.value, after.searchable.value) == (1, 1, 1)
        assert all(issuer.cik != CIK2 for issuer in stack.new_client().list_all_issuers())


def test_workflow_2_catalogue_search_filters_detail_and_caps(tmp_path: Path, contract: dict[str, Any]) -> None:
    with full_stack(tmp_path, two_issuers=True) as stack:
        client = stack.client
        everyone = client.list_issuers(IssuerFilters()).data
        assert [i.cik for i in everyone.items] == [CIK2, CIK]  # ordered by name
        assert all(i.research_ready and i.readiness.value == "indexed" for i in everyone.items)
        assert everyone.items[0].latest_qualifying_filing_date is not None
        # Search by name, ticker and CIK uses the catalogue's own matching.
        assert [i.cik for i in client.list_issuers(IssuerFilters(q="coatings")).data.items] == [CIK2]
        assert [i.cik for i in client.list_issuers(IssuerFilters(q="SYNC")).data.items] == [CIK2]
        assert [i.cik for i in client.list_issuers(IssuerFilters(q=CIK)).data.items] == [CIK]
        # Filters.
        assert len(client.list_issuers(IssuerFilters(classification=["core"])).data.items) == 2
        assert client.list_issuers(IssuerFilters(classification=["adjacent"])).data.items == []
        assert len(client.list_issuers(IssuerFilters(availability_tier=["A"], has_form=["10-K"])).data.items) == 2
        assert client.list_issuers(IssuerFilters(research_ready=False)).data.items == []
        assert len(client.list_issuers(IssuerFilters(sic=["2821"])).data.items) == 2
        # Cursor paging.
        first = client.list_issuers(IssuerFilters(limit=1)).data
        assert first.total == 2 and first.next_cursor == "o1"
        second = client.list_issuers(IssuerFilters(limit=1, cursor=first.next_cursor)).data
        assert [i.cik for i in second.items] == [CIK] and second.next_cursor is None
        facets = client.get_facets().data
        assert {(f.value, f.count) for f in facets.classifications} == {("core", 2)}
        assert {(f.value, f.count) for f in facets.sic_codes} == {("2821", 2)}
        detail = client.get_issuer(CIK2).data
        assert detail.name == NAME2 and detail.eligibility.classification.value == "core"
        assert detail.latest_filing is not None and detail.latest_filing.accession in (TENK2, TENK2.replace("000010", "000030"))
        assert detail.company_facts.status in ("available", "partial")
        assert {r.kind for r in detail.source_references} == {"submissions", "company_facts", "company_page"}
        assert all(r.url and r.url.startswith(("https://data.sec.gov/", "https://www.sec.gov/")) for r in detail.source_references)
        with pytest.raises(ApiNotFoundError):
            client.get_issuer("0000000042")
        with pytest.raises(ApiValidationError):
            client.list_issuers(IssuerFilters(cursor="not-a-cursor"))
        assert_conforms(stack, contract)


# --- Workflow 3: research query -------------------------------------------------------------------


def test_workflow_3_research_question_end_to_end(tmp_path: Path, contract: dict[str, Any]) -> None:
    with full_stack(tmp_path) as stack:
        client = stack.client
        visitor = VisitorSession()
        request = ResearchRequest(question=QUESTION, selected_ciks=[CIK])
        with pytest.raises(ApiAdvisoryRequiredError):  # the advisory gate comes first
            client.run_research(visitor, request)
        client.accept_advisory(visitor, client.get_advisory().data.version)
        run = client.run_research(visitor, request)
        state = run.state
        assert state.status.value == "completed" and state.result is not None
        answer = state.result
        assert answer.outcome == "answered"
        assert [b.kind for b in answer.blocks] == ["fact"] and answer.blocks[0].citation_labels == ["E1"]
        assert "[1]" not in answer.blocks[0].text
        assert {s.id: s.state for s in state.steps}["verify"] == "done"
        citation = answer.citations[0]
        assert citation.validation == "verified" and citation.kind == "filing_text"
        assert (citation.cik, citation.accession, citation.form.value) == (CIK, TENK, "10-K")
        assert citation.sec_document_url and citation.sec_document_url.startswith("https://www.sec.gov/Archives/edgar/data/9990001/")
        assert answer.context.effective == [CIK] and answer.context.user_selected == [CIK]
        assert answer.context.cap == 12 and answer.disclaimer.startswith("Factual analysis of SEC filings")
        # The UI's own audit accepts every statement as supported.
        audited = audit_answer(answer)
        assert not audited.has_unverified and not audited.unresolved_labels, audited
        assert [a.effective for a in audited.blocks] == ["fact"]
        assert [r.purpose for r in stack.fakes.chat.requests] == ["planner", "synthesis"]
        # Another visitor cannot read the run.
        other = VisitorSession()
        client.accept_advisory(other, client.get_advisory().data.version)
        with pytest.raises(ApiNotFoundError):
            stack.client._backend.execute(
                BY_ID["getResearchQuery"], path_params={"query_id": state.query_id}, session_id=other.session_id
            )
        assert_conforms(stack, contract)


def test_research_context_reports_excluded_selection(tmp_path: Path) -> None:
    with full_stack(tmp_path) as stack:
        client = stack.client
        visitor = VisitorSession()
        client.accept_advisory(visitor, client.get_advisory().data.version)
        run = client.run_research(visitor, ResearchRequest(question=QUESTION, selected_ciks=[CIK, "0000000042"]))
        context = run.state.result.context  # type: ignore[union-attr]
        assert context.user_selected == [CIK, "0000000042"] and context.effective == [CIK]
        assert [(e.cik, e.reason) for e in context.excluded] == [("0000000042", "not_found")]


# --- Workflow 4: filing evidence ------------------------------------------------------------------


def test_workflow_4_citation_resolves_to_filing_section_and_original_artifact(
    tmp_path: Path, contract: dict[str, Any]
) -> None:
    with full_stack(tmp_path) as stack:
        client = stack.client
        visitor = VisitorSession()
        client.accept_advisory(visitor, client.get_advisory().data.version)
        citation = client.run_research(visitor, ResearchRequest(question=QUESTION, selected_ciks=[CIK])).state.result.citations[0]  # type: ignore[union-attr]
        filing = client.get_filing(citation.cik, citation.accession).data
        assert filing.sec_index_url == citation.sec_index_url and filing.index_ready
        assert {s.stage: s.state.value for s in filing.stages}["indexed"] == "succeeded"
        # Original artifact provenance: the SHA-256 shown is the registry's, and the stored bytes hash to it.
        primary = next(a for a in filing.artifacts if a.kind == "primary_document")
        assert primary.preserved and primary.sec_url and primary.sec_url.startswith("https://www.sec.gov/Archives/")
        stored = stack.app.artifacts.get(__import__("uuid").UUID(primary.artifact_id))
        assert stored.sha256 == primary.sha256
        with stack.app.artifacts.open_bytes(stored.artifact_id) as handle:
            assert hashlib.sha256(handle.read()).hexdigest() == primary.sha256
        # The locator's section is a stored section of this filing, and its excerpt holds the quote.
        assert citation.locator.section_id in {s.section_id for s in filing.sections}
        excerpt = client.get_section(citation.cik, citation.accession, citation.locator.section_id).data  # type: ignore[arg-type]
        assert citation.locator.chunk_id in excerpt.chunk_ids
        assert citation.excerpt and citation.excerpt in excerpt.text
        tenk = stack.app.filings.get_filing(TENK)
        chunk_ids = {str(c.chunk_id) for c in stack.app.documents.chunks_for_filing(tenk.filing_id, CHUNKER_ID)}
        assert set(excerpt.chunk_ids) <= chunk_ids and len(excerpt.text) <= 6000
        # Lists, a missing filing and a fabricated section id.
        listed = client.list_filings(FilingFilters(cik=[CIK], form=["10-K"])).data
        assert [f.accession for f in listed.items] == [TENK] and listed.items[0].processing == "complete"
        with pytest.raises(ApiNotFoundError):
            client.get_filing(CIK, "0009990001-26-999999")
        with pytest.raises(ApiNotFoundError):
            client.get_section(CIK, TENK, "item_1a")
        assert_conforms(stack, contract)


# --- Workflow 5: financial analysis ---------------------------------------------------------------


def test_workflow_5_deterministic_financial_series_with_provenance(tmp_path: Path, contract: dict[str, Any]) -> None:
    with full_stack(tmp_path) as stack:
        client = stack.client
        catalogue = client.list_metrics().data
        ids = {m.id for m in catalogue.metrics}
        assert {"gross_margin_fy", "net_profit_margin_fy", "total_assets", "revenue_growth_yoy_fy"} <= ids
        assert "capex_to_revenue_fy" not in ids  # A3: not approved, not exposed
        gross = next(m for m in catalogue.metrics if m.id == "gross_margin_fy")
        assert gross.unit == "percent" and gross.category == "margins" and "/" in gross.formula
        request = SeriesRequest(cik=CIK, metric_ids=["gross_margin_fy", "net_profit_margin_fy", "total_assets", "revenue_growth_yoy_fy"], periods=3)
        series = client.get_series(request).data
        by_id = {s.metric.id: s for s in series.series}
        point = by_id["gross_margin_fy"].points[-1]
        assert (point.period.label, point.status, point.unit) == ("FY2025", "ok", "percent")
        assert Decimal(point.value) == Decimal(25)  # 1,141,750,000 / 4,567,000,000 in percentage points
        assert Decimal(by_id["net_profit_margin_fy"].points[-1].value) == Decimal(10)
        assert Decimal(by_id["total_assets"].points[-1].value) == Decimal(9000000000)
        assert all(src.accession == TENK and src.form.value == "10-K" for src in point.sources)
        # Revenue growth needs FY2024 revenue, which the synthetic facts do not report: stated, not invented.
        growth = by_id["revenue_growth_yoy_fy"].points
        assert all(p.value is None and p.reason for p in growth if p.status != "ok")
        assert any(n.code in ("PERIODS_NOT_COMPUTED", "CALCULATED_NOT_ADJUSTED") for n in series.notes)
        fresh = stack.new_client()  # a second client: no client cache, a new request to the engine
        assert fresh.get_series(request).data.series == series.series  # deterministic
        with pytest.raises(ApiValidationError):
            client.get_series(SeriesRequest(cik=CIK, metric_ids=["capex_to_revenue_fy"]))
        assert_conforms(stack, contract)


# --- Workflow 6: company comparison ---------------------------------------------------------------


def test_workflow_6_comparison_of_two_issuers(tmp_path: Path, contract: dict[str, Any]) -> None:
    with full_stack(tmp_path, two_issuers=True) as stack:
        client = stack.client
        metric_ids = ["gross_margin_fy", "net_profit_margin_fy", "total_assets", "revenue_fy", "current_ratio", "debt_to_equity_v1", "capex_fy"]
        result = client.compare(ComparisonRequest(ciks=[CIK, CIK2], metric_ids=metric_ids, period=PeriodSelector())).data
        assert [c.cik for c in result.columns] == [CIK, CIK2]
        assert all(c.period_end and c.period_end.isoformat() == "2025-12-31" for c in result.columns)
        consistency = result.consistency
        assert consistency.periods_aligned and consistency.units_consistent and consistency.currency_consistent
        assert consistency.comparable
        cells = {(c.cik, c.metric_id): c for c in result.cells}
        assert len(cells) == 2 * len(metric_ids)  # seven metrics span two engine batches
        assert Decimal(cells[(CIK, "revenue_fy")].value) == Decimal(4567000000)  # type: ignore[arg-type]
        assert Decimal(cells[(CIK2, "revenue_fy")].value) == Decimal(2283500000)  # type: ignore[arg-type]
        for cik, accession in ((CIK, TENK), (CIK2, TENK2)):
            ok = cells[(cik, "gross_margin_fy")]
            assert ok.status == "ok" and ok.sources and all(s.accession == accession for s in ok.sources)
            missing = cells[(cik, "current_ratio")]
            assert missing.status == "not_computable" and missing.value is None
            assert missing.reason and "missing" in missing.reason
        assert not any("-" in n.message and "issuer " in n.message for n in consistency.notes)  # no internal ids
        # A specific fiscal year aligns both issuers on the same label.
        fy = client.compare(ComparisonRequest(ciks=[CIK, CIK2], metric_ids=["gross_margin_fy"], period=PeriodSelector(basis="fiscal_year", fiscal_year=2025))).data
        assert fy.consistency.periods_aligned
        with pytest.raises(ApiNotFoundError):
            client.compare(ComparisonRequest(ciks=[CIK, "0000000042"], metric_ids=["gross_margin_fy"]))
        assert_conforms(stack, contract)


# --- contract, routes and secrets -----------------------------------------------------------------


def test_the_backend_serves_exactly_the_canonical_route_table(tmp_path: Path) -> None:
    with full_stack(tmp_path, pipeline=False) as stack:
        app = stack.http.app
        served = {
            (method, route.path.removeprefix(BASE_PATH))  # type: ignore[attr-defined]
            for route in app.routes  # type: ignore[attr-defined]
            for method in getattr(route, "methods", set()) or set()
            if getattr(route, "path", "").startswith(BASE_PATH + "/") and method in ("GET", "POST")
            and not getattr(route, "path", "").endswith("/openapi.json")
        }
        assert served == {(op.method, op.path) for op in OPERATIONS}


def test_every_canonical_operation_conforms_and_no_secret_leaves(tmp_path: Path, contract: dict[str, Any]) -> None:
    with full_stack(tmp_path, two_issuers=True) as stack:
        client = stack.client
        visitor = VisitorSession()
        client.get_health(), client.get_capabilities(), client.get_system_status(), client.get_dashboard()
        client.accept_advisory(visitor, client.get_advisory().data.version)
        client.list_issuers(IssuerFilters()), client.get_facets(), client.get_issuer(CIK)
        page = client.list_filings(FilingFilters())
        detail = client.get_filing(CIK, TENK).data
        client.get_section(CIK, TENK, detail.sections[0].section_id)
        client.list_metrics()
        client.compare(ComparisonRequest(ciks=[CIK, CIK2], metric_ids=["gross_margin_fy"]))
        client.get_series(SeriesRequest(cik=CIK, metric_ids=["gross_margin_fy"]))
        research = client.run_research(visitor, ResearchRequest(question=QUESTION, selected_ciks=[CIK]))
        client.list_traces(visitor)
        client.get_trace(visitor, research.state.query_id)
        assert page.data.items
        seen = assert_conforms(stack, contract)
        assert seen == {op.operation_id for op in OPERATIONS}
        everything = b"".join(r.content for r in stack.transport.responses).decode("utf-8")
        for secret in (HMAC_KEY, "DO-NOT-LEAK"):
            assert secret not in everything
        token = visitor.session_id
        assert token is not None
        bodies_with_token = [r for r in stack.transport.responses if token.encode() in r.content]
        assert len(bodies_with_token) == 1  # only the createSession response that issued it
        for request in stack.transport.requests:
            assert token not in str(request.url)


def test_expired_session_is_renewed_and_wrong_advisory_version_refused(tmp_path: Path) -> None:
    with full_stack(tmp_path) as stack:
        client = stack.client
        visitor = VisitorSession()
        client.ensure_session(visitor)
        with pytest.raises(ApiValidationError) as wrong:
            client.accept_advisory(visitor, "advisory.v0")
        assert wrong.value.code == "ADVISORY_VERSION_MISMATCH" and wrong.value.status == 400
        # A token the server does not know is "expired" (410); the client renews and re-accepts once.
        visitor.session_id = "x" * 43
        visitor.accepted_version = client.get_advisory().data.version
        with pytest.raises(ApiSessionExpiredError):
            stack.client._backend.execute(
                BY_ID["getResearchQuery"], path_params={"query_id": "0" * 36}, session_id=visitor.session_id
            )
        run = client.run_research(visitor, ResearchRequest(question=QUESTION, selected_ciks=[CIK]))
        assert run.state.status.value == "completed" and visitor.session_id != "x" * 43
