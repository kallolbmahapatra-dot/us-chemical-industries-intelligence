"""The canonical public API v1 router (``cii.api.public_v1``) over fakes of the domain Protocols.

Covers what the full-stack suite (``tests/integration_app``) cannot reach with one or two
synthetic issuers: the explicit-selection cap with many research-ready issuers, how the D-04
research context is reported, invisibility of excluded issuers, the two-step session against the
internal routes, production gating of the internal routes, request validation that never echoes a
submitted value, and the pure mapping rules.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from starlette.testclient import TestClient

from cii.api.app import SESSION_HEADER, create_app
from cii.api.public_v1 import mapping as m
from cii.app_services.catalogue import CatalogueAppService, FinanceAppService
from cii.app_services.container import ApiLimits, ServiceContainer
from cii.app_services.public_views import PublicReadService
from cii.app_services.research import ResearchAppService, ResearchRunner
from cii.app_services.sessions import InMemorySessionRepository, VisitorSessionService
from cii.app_services.status import ProviderConfiguration, SystemStatusService, VisitorAdvisory
from cii.contracts.agent import DISCLAIMER, AnswerEnvelope
from cii.contracts.app_views import ServiceMode
from cii.contracts.enums import IndustryClassification, RunStatus
from cii.platform.clock import FixedClock
from cii.platform.jobs.queue import InMemoryJobQueue
from tests.fakes.app_services import (
    NOW,
    FakeAgent,
    FakeArtifactRegistry,
    FakeAvailability,
    FakeCatalogueQuery,
    FakeEngine,
    FakeFilingRegistry,
    FakeMetrics,
    FakeQueryRunQuery,
    VanishingSessionRepository,
    catalogue_entry,
)

HMAC_KEY = "public-v1-session-hmac-DO-NOT-LEAK-0123456789"
READY = [f"00000001{n:02d}" for n in range(1, 15)]  # 14 research-ready issuers
NOT_READY = "0000000200"
EXCLUDED = "0000000300"
API = "/api/v1"


def _container(
    *,
    internal_routes: bool = True,
    entries: list[Any] | None = None,
    session_repo: InMemorySessionRepository | None = None,
    agent: FakeAgent | None = None,
) -> ServiceContainer:
    clock = FixedClock(NOW)
    advisory = VisitorAdvisory.load()
    sessions = VisitorSessionService(
        session_repo or InMemorySessionRepository(), hmac_key=HMAC_KEY, advisory_version=advisory.version, ttl=timedelta(hours=1), clock=clock
    )
    excluded = catalogue_entry(EXCLUDED, "Excluded Pharma").model_copy(update={"classification": IndustryClassification.excluded})
    catalogue = FakeCatalogueQuery(
        entries
        if entries is not None
        else [catalogue_entry(c, f"Ready Chemicals {c[-2:]}") for c in READY]
        + [catalogue_entry(NOT_READY, "Not Ready Corp", selectable=False), excluded]
    )
    jobs = InMemoryJobQueue(clock)
    runner = ResearchRunner(agent or FakeAgent(), FakeQueryRunQuery())
    return ServiceContainer(
        sessions=sessions,
        advisory=advisory,
        catalogue=CatalogueAppService(catalogue, FakeAvailability(), FakeFilingRegistry(), FakeArtifactRegistry(), jobs, clock=clock),
        finance=FinanceAppService(FakeEngine(), FakeMetrics(), catalogue),
        research=ResearchAppService(sessions, catalogue, runner),
        status=SystemStatusService(
            ProviderConfiguration(
                chat_configured=True,
                embeddings_configured=True,
                vector_store_configured=True,
                object_store_configured=True,
                object_store_writes_authorized=False,
                sec_egress_authorized=False,
                serving_index_known=True,
            ),
            mode=ServiceMode.live,
            database=None,
            clock=clock,
        ),
        limits=ApiLimits(limiter_secret="limiter-secret-DO-NOT-LEAK-87654321"),
        on_shutdown=(runner.shutdown,),
        public=PublicReadService(catalogue, FakeFilingRegistry(), FakeArtifactRegistry(), None, None, jobs),
        internal_routes_enabled=internal_routes,
    )


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app(_container())) as test_client:
        yield test_client


def _accepted(client: TestClient) -> dict[str, str]:
    token = client.post(f"{API}/sessions", json={}).json()["data"]["session_id"]
    version = client.get(f"{API}/advisory").json()["data"]["version"]
    accepted = client.post(f"{API}/sessions/current/advisory-acceptance", json={"advisory_version": version, "accepted": True}, headers={SESSION_HEADER: token})
    assert accepted.status_code == 200, accepted.text
    return {SESSION_HEADER: token}


# --- selection caps and the D-04 context ------------------------------------------------------------


def test_capabilities_report_both_caps(client: TestClient) -> None:
    data = client.get(f"{API}/capabilities").json()["data"]
    assert (data["max_selected_issuers"], data["max_research_ready_issuers"]) == (5, 12)


def test_more_than_five_research_ready_selected_issuers_are_refused(client: TestClient) -> None:
    headers = _accepted(client)
    response = client.post(f"{API}/research/queries", json={"question": "Risk factors?", "selected_ciks": READY[:6]}, headers=headers)
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "INPUT_TOO_MANY_ISSUERS" and error["details"] == {"max_issuers": 5}


def test_not_research_ready_and_excluded_selections_are_left_out_not_refused(client: TestClient) -> None:
    headers = _accepted(client)
    body = {"question": "Risk factors?", "selected_ciks": [*READY[:3], NOT_READY, EXCLUDED]}
    response = client.post(f"{API}/research/queries", json=body, headers=headers)
    assert response.status_code == 202, response.text
    assert response.json()["data"]["status"] == "queued" and response.json()["data"]["deadline_seconds"] == 390


def test_context_reports_selection_recency_and_exclusions() -> None:
    names = {c: c for c in [*READY, NOT_READY, "0000000999"]}
    ready = {c: True for c in READY} | {NOT_READY: False}
    known = set(READY) | {NOT_READY}
    effective = READY[:12]
    context = m.context(cap=12, requested=[READY[3], READY[0], NOT_READY, "0000000999", READY[13]], effective=effective, names=names, ready=ready, known=known)
    assert context.user_selected == [READY[3], READY[0], NOT_READY, "0000000999", READY[13]]
    assert context.added_by_recency == [c for c in effective if c not in (READY[3], READY[0])]
    assert {(e.cik, e.reason) for e in context.excluded} == {
        (NOT_READY, "not_research_ready"),
        ("0000000999", "not_found"),
        (READY[13], "cap_reached"),
    }


def test_comparison_of_more_than_five_issuers_is_refused(client: TestClient) -> None:
    response = client.post(f"{API}/analysis/comparison", json={"ciks": READY[:6], "metric_ids": ["gross_margin_fy"]})
    assert response.status_code == 422 and response.json()["error"]["code"] == "INPUT_TOO_MANY_ISSUERS"


# --- visibility, validation and sessions -------------------------------------------------------------


def test_excluded_issuers_are_invisible(client: TestClient) -> None:
    listed = client.get(f"{API}/issuers", params={"limit": 200}).json()["data"]
    assert EXCLUDED not in {i["cik"] for i in listed["items"]} and listed["total"] == len(READY) + 1
    assert client.get(f"{API}/issuers/{EXCLUDED}").status_code == 404
    assert client.get(f"{API}/issuers/0000000042").status_code == 404


def test_validation_errors_name_the_field_never_the_value(client: TestClient) -> None:
    secretish = "x" * 150 + "DO-NOT-ECHO"
    response = client.get(f"{API}/issuers", params={"q": secretish})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR" and error["details"] == {"field": "q"}
    assert "DO-NOT-ECHO" not in response.text
    unknown = client.get(f"{API}/issuers", params={"surprise": "1"})
    assert unknown.status_code == 422 and unknown.json()["error"]["details"] == {"field": "surprise"}
    assert client.get(f"{API}/issuers/12345").status_code == 422  # a CIK has 10 digits here
    not_json = client.post(f"{API}/sessions", content=b"{}", headers={"Content-Type": "text/plain"})
    assert not_json.status_code == 415


def test_session_errors_use_the_canonical_codes(client: TestClient) -> None:
    missing = client.post(f"{API}/research/queries", json={"question": "q"})
    assert missing.status_code == 410 and missing.json()["error"]["code"] == "SESSION_EXPIRED"
    token = client.post(f"{API}/sessions", json={}).json()["data"]["session_id"]
    pending = client.post(f"{API}/research/queries", json={"question": "q"}, headers={SESSION_HEADER: token})
    assert pending.status_code == 403 and pending.json()["error"]["code"] == "ADVISORY_REQUIRED"
    wrong = client.post(f"{API}/sessions/current/advisory-acceptance", json={"advisory_version": "advisory.v0", "accepted": True}, headers={SESSION_HEADER: token})
    assert wrong.status_code == 400 and wrong.json()["error"]["code"] == "ADVISORY_VERSION_MISMATCH"


def test_a_session_deleted_while_a_request_waits_for_it_is_refused_and_starts_no_research() -> None:
    """Visitor-history retention (ADR-0020) deletes a session between a request's lookup and its
    activity update: 410 ``SESSION_EXPIRED`` like any missing session, and no research run starts."""
    repository, agent = VanishingSessionRepository(), FakeAgent()
    with TestClient(create_app(_container(session_repo=repository, agent=agent))) as client:
        headers = _accepted(client)
        repository.delete_after = "read"
        refused = client.post(f"{API}/research/queries", json={"question": "Risk factors?", "selected_ciks": READY[:1]}, headers=headers)
        assert refused.status_code == 410, refused.text
        assert refused.json()["error"]["code"] == "SESSION_EXPIRED" and "data" not in refused.json()
        assert agent.requests == []  # the agent was never asked
        assert repository.count() == 0  # and the session was not brought back
        assert client.post(f"{API}/research/queries", json={"question": "Risk factors?"}, headers=headers).status_code == 410

        # Deleted after the activity update of an acceptance request: the acceptance itself finds
        # no row. That is a missing session, not a wrong advisory version.
        version = client.get(f"{API}/advisory").json()["data"]["version"]
        token = client.post(f"{API}/sessions", json={}).json()["data"]["session_id"]
        repository.delete_after = "write"
        accepted = client.post(f"{API}/sessions/current/advisory-acceptance", json={"advisory_version": version, "accepted": True}, headers={SESSION_HEADER: token})
        assert accepted.status_code == 410, accepted.text
        assert accepted.json()["error"]["code"] == "SESSION_EXPIRED"
        assert repository.count() == 0


def test_a_pending_public_session_cannot_use_the_internal_routes(client: TestClient) -> None:
    token = client.post(f"{API}/sessions", json={}).json()["data"]["session_id"]
    internal = client.post("/api/internal/v1/research", json={"question": "q"}, headers={SESSION_HEADER: token})
    assert internal.status_code == 403 and internal.json()["error"]["code"] == "ADVISORY_NOT_ACCEPTED"


def test_internal_routes_can_be_switched_off_without_touching_the_public_api() -> None:
    with TestClient(create_app(_container(internal_routes=False))) as off:
        assert off.get("/api/internal/v1/advisory").status_code == 404
        assert off.get(f"{API}/advisory").status_code == 200
        assert off.get("/health/ready").status_code == 200 and off.get("/health/live").status_code == 200


def test_public_routes_answer_503_without_the_read_views() -> None:
    container = dataclasses.replace(_container(), public=None)
    with TestClient(create_app(container)) as no_views:
        response = no_views.get(f"{API}/issuers")
        assert response.status_code == 503 and response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
        assert no_views.get(f"{API}/health").status_code == 200


def test_settings_turn_internal_routes_off_in_production() -> None:
    from cii.config import Settings
    from tests.helpers import BASE_ENV

    production = Settings.from_env({**BASE_ENV, "CII_ENVIRONMENT": "production"})
    local = Settings.from_env({**BASE_ENV, "CII_ENVIRONMENT": "local"})
    forced = Settings.from_env({**BASE_ENV, "CII_ENVIRONMENT": "production", "CII_API_INTERNAL_ROUTES_ENABLED": "true"})
    assert (production.api_internal_routes_enabled, local.api_internal_routes_enabled, forced.api_internal_routes_enabled) == (False, True, True)


# --- pure mapping rules ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (Decimal("0.25"), "0.25"),
        (Decimal("1E+3"), "1000"),
        (Decimal(4567000000), "4567000000"),
        (Decimal("-0.000"), "0"),
        (Decimal(1) / Decimal(3), "0.3333333333"),
        (Decimal("123456789012.5"), "123456789012.5"),
    ],
)
def test_decimal_strings_are_fixed_point(value: Decimal, text: str) -> None:
    assert m.decimal_str(value) == text


def test_percent_metrics_are_sent_in_percentage_points() -> None:
    assert m.wire_value(Decimal("0.2431"), "percent") == "24.31"
    assert m.wire_value(Decimal("1.5"), "ratio") == "1.5"


def test_answer_parts_follow_the_agents_labelled_sections() -> None:
    markdown = (
        "> Note: Only filings in the selected period were used.\n\n"
        "**Source facts**\n\n- Revenue rose [1].\n- Permits apply [2].\n\n"
        "**Calculated metrics**\n\n- Gross margin, Acme, FY2025: 25.0% (calculated by the CII engine; see the calculation trace)\n\n"
        "**Interpretation**\n\n_Model interpretation of the cited facts, not a sourced fact or advice._\n\n- Demand seems resilient.\n\n"
        "**Limitations**\n\n- No 10-Q was indexed.\n\n"
        f"_{DISCLAIMER}_"
    )
    statements, notes = m.answer_parts(markdown, DISCLAIMER)
    assert notes == ["Only filings in the selected period were used."]
    assert [kind for kind, _ in statements] == ["fact", "fact", "calculation", "interpretation", "missing_evidence"]
    assert all(DISCLAIMER not in text for _, text in statements)


def test_abstention_template_is_not_shown_as_model_interpretation() -> None:
    markdown = (
        "There is not enough valid evidence to answer this question.\n"
        "**What is missing:** no matching passages were found.\n"
        "**What is available:** ACME: latest tracked 10-K filed 2026-02-20.\n"
        "Try a narrower question.\n"
        f"_{DISCLAIMER}_"
    )
    envelope = AnswerEnvelope(
        query_run_id=__import__("uuid").uuid4(), status=RunStatus.abstained, answer_markdown=markdown, citations=[],
        calculations=[], warnings=[], freshness=[], refusal=None, disclaimer=DISCLAIMER, trace_id=None,
    )
    blocks, notes = m.answer_blocks(envelope, {}, {}, {})
    assert [b.kind for b in blocks] == ["missing_evidence"] and notes == []
    abstention = m.abstention(envelope)
    assert abstention is not None and abstention.reason == "insufficient_evidence"
    assert abstention.message.startswith("There is not enough valid evidence")
    assert abstention.suggestions == ["What is available: ACME: latest tracked 10-K filed 2026-02-20.", "Try a narrower question."]


def test_each_calculated_statement_points_at_its_own_period() -> None:
    # Live answer 2026-11-28 ("Dow's net sales for 2025 and 2024"): keyed by metric label alone, the
    # FY2024 engine line pointed at the FY2025 calculation, and the model's own sentences, which cite
    # the calculations, pointed at none and were shown as unverified.
    markdown = (
        "**Calculated metrics**\n\n"
        "- Dow's net sales for FY2024 were USD 42,964.0 million [1].\n"
        "- Dow's net sales for FY2025 were USD 39,968.0 million [2].\n"
        "- Both figures together [1] [2].\n"
        "- Revenue (reported), fiscal year, DOW INC., FY2024: USD 42,964.0 million (calculated by the CII engine; see the calculation trace)\n"
        "- Revenue (reported), fiscal year, DOW INC., FY2025: USD 39,968.0 million (calculated by the CII engine; see the calculation trace)\n\n"
        f"_{DISCLAIMER}_"
    )
    envelope = AnswerEnvelope(
        query_run_id=__import__("uuid").uuid4(), status=RunStatus.completed, answer_markdown=markdown, citations=[],
        calculations=[], warnings=[], freshness=[], refusal=None, disclaimer=DISCLAIMER, trace_id=None,
    )
    ids = {
        "Revenue (reported), fiscal year, DOW INC., FY2024:": "calc-2024",
        "Revenue (reported), fiscal year, DOW INC., FY2025:": "calc-2025",
    }
    blocks, _notes = m.answer_blocks(envelope, {}, ids, {}, calculation_by_citation={1: "calc-2024", 2: "calc-2025"})
    assert [b.calculation_id for b in blocks] == ["calc-2024", "calc-2025", None, "calc-2024", "calc-2025"]


def test_the_same_metric_for_different_issuers_keeps_each_issuers_calculation() -> None:
    # Live evaluation case CII-US-078 (2026-11-28): revenue for Dow, Air Products and Albemarle; keyed
    # by metric label alone, all three engine lines showed Albemarle's calculation.
    lines = [
        "Revenue (reported), fiscal year, DOW INC., FY2025: USD 39,968.0 million",
        "Revenue (reported), fiscal year, Air Products & Chemicals, Inc., FY2026: USD 12,990.9 million",
        "Revenue (reported), fiscal year, ALBEMARLE CORP, FY2025: USD 5,142.7 million",
    ]
    markdown = "**Calculated metrics**\n\n" + "".join(
        f"- {line} (calculated by the CII engine; see the calculation trace)\n" for line in lines
    ) + f"\n_{DISCLAIMER}_"
    envelope = AnswerEnvelope(
        query_run_id=__import__("uuid").uuid4(), status=RunStatus.completed, answer_markdown=markdown, citations=[],
        calculations=[], warnings=[], freshness=[], refusal=None, disclaimer=DISCLAIMER, trace_id=None,
    )
    ids = {line.split(": USD")[0] + ":": f"calc-{n}" for n, line in enumerate(lines)}
    blocks, _notes = m.answer_blocks(envelope, {}, ids, {})
    assert [b.calculation_id for b in blocks] == ["calc-0", "calc-1", "calc-2"]


def test_a_sentence_comparing_issuers_carries_every_calculation_it_cites() -> None:
    """Live acceptance 2026-12-02 (Scenario 2, Dow vs Eastman): the model's comparison sentences cite one
    calculation per issuer; with only ``calculation_id`` they resolved to none and the UI showed three correct,
    validated statements as unverified. They now carry every calculation (contract 1.3.0)."""
    markdown = (
        "**Calculated metrics**\n\n"
        "- Dow Inc. reported revenue of USD 39,968.0 million for FY2025, while Eastman Chemical Co. reported "
        "revenue of USD 8,752.0 million for the same period [1] [2].\n"
        "- Dow Inc. had a pretax margin of -6.3%, whereas Eastman Chemical Co. had a pretax margin of 6.5% [3] [4] [3].\n"
        "- Neither company's operating margin is available for FY2025 [5] [6].\n"
        "- Revenue (reported), fiscal year, DOW INC., FY2025: USD 39,968.0 million (calculated by the CII engine; see the calculation trace)\n\n"
        f"_{DISCLAIMER}_"
    )
    envelope = AnswerEnvelope(
        query_run_id=__import__("uuid").uuid4(), status=RunStatus.completed, answer_markdown=markdown, citations=[],
        calculations=[], warnings=[], freshness=[], refusal=None, disclaimer=DISCLAIMER, trace_id=None,
    )
    by_citation = {1: "rev-dow", 2: "rev-emn", 3: "ptm-dow", 4: "ptm-emn", 5: "opm-dow", 6: "opm-emn"}
    ids = {"Revenue (reported), fiscal year, DOW INC., FY2025:": "rev-dow"}
    blocks, _notes = m.answer_blocks(envelope, {}, ids, {}, calculation_by_citation=by_citation)
    assert [(b.calculation_id, b.calculation_ids) for b in blocks] == [
        (None, ["rev-dow", "rev-emn"]),
        (None, ["ptm-dow", "ptm-emn"]),  # in citation order, each once
        (None, []),  # no figure: not a calculated value (L05), whatever it cites
        ("rev-dow", ["rev-dow"]),
    ]


def test_a_calculated_sentence_without_a_figure_is_not_shown_as_a_calculated_value() -> None:
    """Live acceptance 2026-11-30 (L05): "Eastman's net income ... is not provided in the evidence [1]",
    citing Dow's calculation, was displayed as a calculated value with Dow's figure."""
    markdown = (
        "**Calculated metrics**\n\n"
        "- Dow Inc. reported total revenue of USD 39,968.0 million for fiscal year 2025 (FY2025) [1].\n"
        "- Eastman's net income for fiscal year 2025 is not provided in the evidence (FY2025) [1].\n\n"
        f"_{DISCLAIMER}_"
    )
    envelope = AnswerEnvelope(
        query_run_id=__import__("uuid").uuid4(), status=RunStatus.completed, answer_markdown=markdown, citations=[],
        calculations=[], warnings=[], freshness=[], refusal=None, disclaimer=DISCLAIMER, trace_id=None,
    )
    blocks, _notes = m.answer_blocks(envelope, {}, {}, {}, calculation_by_citation={1: "calc-dow-revenue"})
    assert [(b.kind, b.calculation_id) for b in blocks] == [("calculation", "calc-dow-revenue"), ("calculation", None)]


# --- dashboard and filing list are counted and paged in the store -----------------------------------


class _StorePagedRegistry(FakeFilingRegistry):
    """Offers store-side paging; fails the test if the whole registry is listed."""

    def __init__(self, filings: list[Any]) -> None:
        super().__init__(filings)
        self.calls: list[str] = []
        self._plain = PublicReadService(FakeCatalogueQuery([]), FakeFilingRegistry(filings), FakeArtifactRegistry(), None, None, None)  # type: ignore[arg-type]

    def list_filings(self, q: Any) -> list[Any]:
        raise AssertionError(f"the whole registry was listed: {q}")

    def page_filings(self, q: Any, *, offset: int = 0, limit: int = 100, **narrow: Any) -> list[Any]:
        self.calls.append("page")
        return self._plain.filing_page(issuer_ids=q.issuer_ids, form_families=q.form_families, filed_from=q.filing_date_from,
                                       filed_to=q.filing_date_to, offset=offset, limit=limit, **narrow)[1]

    def count_filings(self, q: Any, **narrow: Any) -> int:
        self.calls.append("count")
        total = self._plain.filing_page(issuer_ids=q.issuer_ids, form_families=q.form_families, filed_from=q.filing_date_from,
                                        filed_to=q.filing_date_to, **narrow)[0]
        assert total is not None
        return total

    def form_rollup(self, issuer_ids: Any) -> Any:
        self.calls.append("rollup")
        return self._plain.filing_rollup(issuer_ids)


def _filings() -> list[Any]:
    from datetime import date as d

    from cii.contracts.ids import issuer_id_for
    from tests.fakes.catalogue import FilingSpec, make_filing

    out = []
    for n, cik in enumerate(READY[:3]):
        out.append(make_filing(issuer_id_for(cik), cik, FilingSpec("10-K", d(2026, 2, 1 + n)), index=1, indexed=n == 0))
        out.append(make_filing(issuer_id_for(cik), cik, FilingSpec("10-Q", d(2026, 5, 1 + n)), index=2))
        out.append(make_filing(issuer_id_for(cik), cik, FilingSpec("8-K", d(2026, 6, 1 + n)), index=3))
    # a filing of an issuer outside the public catalogue, and a form outside the research corpus
    out.append(make_filing(issuer_id_for(EXCLUDED), EXCLUDED, FilingSpec("10-K", d(2026, 7, 1)), index=1))
    out.append(make_filing(issuer_id_for(READY[0]), READY[0], FilingSpec("S-1", d(2026, 7, 2)), index=9))
    return out


def _client_with(registry: Any) -> TestClient:
    container = _container()
    public = container.public
    container = dataclasses.replace(container, public=PublicReadService(public._catalogue, registry, FakeArtifactRegistry(), None, None, public._jobs))
    return TestClient(create_app(container))


def test_the_dashboard_and_filing_list_are_counted_and_paged_in_the_store() -> None:
    """Live acceptance 2026-11-30: both loaded every registered filing (27,981 on production) per
    request and ran the 512 MiB instance out of memory. Same answers, computed in the store."""
    paged = _StorePagedRegistry(_filings())
    with _client_with(paged) as store_client, _client_with(FakeFilingRegistry(_filings())) as plain_client:
        dash = store_client.get(f"{API}/dashboard").json()["data"]
        plain = plain_client.get(f"{API}/dashboard").json()["data"]
        assert {k: v for k, v in dash.items() if k != "health"} == {k: v for k, v in plain.items() if k != "health"}  # health carries a clock
        coverage = {c["form"]: (c["filings_tracked"]["value"], c["filings_indexed"]["value"], c["issuers_with_filing"]["value"]) for c in dash["coverage"]}
        assert coverage["10-K"] == (3, 1, 3) and coverage["10-Q"] == (3, 0, 3) and coverage["8-K"] == (3, 0, 3)
        assert [f["form"] for f in dash["latest_filings"]][:3] == ["8-K", "8-K", "8-K"]  # newest first, S-1 left out
        assert "rollup" in paged.calls and "page" in paged.calls
        for query in ("limit=4", "limit=4&cursor=o4", "form=10-K", f"cik={READY[1]}", "processing=not_started&limit=4",
                      "processing=not_started&limit=4&cursor=o4", "processing=complete&processing=not_started&form=10-K"):
            listed = store_client.get(f"{API}/filings?{query}").json()["data"]
            assert listed == plain_client.get(f"{API}/filings?{query}").json()["data"], query
        first = store_client.get(f"{API}/filings?limit=4").json()["data"]
        assert first["total"] == 9 and len(first["items"]) == 4 and first["next_cursor"] == "o4"
        assert EXCLUDED not in {item["cik"] for item in first["items"]}
        # a processing filter is applied to bounded batches, still never listing the whole registry
        complete = store_client.get(f"{API}/filings?processing=complete").json()["data"]
        assert complete == plain_client.get(f"{API}/filings?processing=complete").json()["data"]
        assert complete["total"] == 1 and complete["items"][0]["form"] == "10-K"


def test_identical_missing_data_warnings_become_one_statement_per_issuer() -> None:
    """Live 2026-12-02: a debt metric without its four debt inputs produced four identical "Reported
    XBRL values ... are not available" blocks in one answer."""
    from uuid import uuid4

    from cii.contracts.data_warning import DataWarning
    from cii.contracts.enums import WarningCode

    issuer, other = uuid4(), uuid4()
    text = "Reported XBRL values needed for this metric are not available for the requested period."
    warnings = [DataWarning(code=WarningCode.FACTS_MISSING, message=text, issuer_id=issuer) for _ in range(4)]
    warnings.append(DataWarning(code=WarningCode.FACTS_MISSING, message=text, issuer_id=other))
    envelope = AnswerEnvelope(
        query_run_id=uuid4(), status=RunStatus.completed, answer_markdown=f"**Source facts**\n\n- A fact.\n\n_{DISCLAIMER}_",
        citations=[], calculations=[], warnings=warnings, freshness=[], refusal=None, disclaimer=DISCLAIMER, trace_id=None,
    )
    blocks, _notes = m.answer_blocks(envelope, {}, {}, {issuer: "0000000001", other: "0000000002"})
    missing = [(b.text, b.cik) for b in blocks if b.kind == "missing_evidence"]
    assert missing == [(text, "0000000001"), (text, "0000000002")]


def test_a_generic_missing_data_card_is_dropped_where_the_limitations_already_name_the_metric() -> None:
    """Live acceptance 2026-12-02 (Dow, Scenario 1): next to "Operating income ..., DOW INC., FY2025: not
    available: the issuer reports no operating income ..." the answer showed a second card, "Reported XBRL
    values needed for this metric are not available ...", that names no metric. It is dropped for an issuer
    whose limitation is already stated, and kept for one whose is not."""
    from uuid import uuid4

    from cii.contracts.data_warning import DataWarning
    from cii.contracts.enums import CalcStatus, ErrorCode, WarningCode
    from tests.fakes.agents import DOW, LYB, calculation

    text = "Reported XBRL values needed for this metric are not available for the requested period."
    lacking = calculation(DOW, "operating_income_fy", value=None, display=None, status=CalcStatus.not_computable,
                          reasons=[ErrorCode.CALC_MISSING_INPUT])
    line = "Operating income (reported), fiscal year, DOW INC., FY2025: not available: the issuer reports no operating income"
    specific = "Total debt, DOW INC., FY2025: not calculated; the reported XBRL values it needs are not available."
    warnings = [
        DataWarning(code=WarningCode.FACTS_MISSING, message=text, issuer_id=DOW.issuer_id),
        DataWarning(code=WarningCode.FACTS_MISSING, message=text, issuer_id=LYB.issuer_id),
        # a warning with its own wording (the executor's disclosure of a failed step) is always kept
        DataWarning(code=WarningCode.FACTS_MISSING, message=specific, issuer_id=DOW.issuer_id),
    ]
    envelope = AnswerEnvelope(
        query_run_id=uuid4(), status=RunStatus.completed,
        answer_markdown=f"**Limitations**\n\n- {line} (us-gaap:OperatingIncomeLoss) for this period.\n\n_{DISCLAIMER}_",
        citations=[], calculations=[lacking], warnings=warnings, freshness=[], refusal=None, disclaimer=DISCLAIMER,
        trace_id=None,
    )
    ids = {"Operating income (reported), fiscal year, DOW INC., FY2025:": str(lacking.calc_id)}
    blocks, _notes = m.answer_blocks(envelope, {}, ids, {DOW.issuer_id: DOW.cik, LYB.issuer_id: LYB.cik})
    missing = [(b.text[:40], b.cik) for b in blocks if b.kind == "missing_evidence"]
    assert missing == [(line[:40], None), (text[:40], LYB.cik), (specific[:40], DOW.cik)]


def test_follow_up_of_reaches_the_agent_and_conversation_context_is_advertised() -> None:
    """Conversation context (2026-12-02): the backend reports ``conversation_context: true`` and passes
    a follow-up's ``follow_up_of`` to the agent as a run id; a value that is no query id of this API is
    dropped (the question stands on its own). Session isolation is the agent's (``load_context``)."""
    import time
    from uuid import UUID

    agent = FakeAgent()
    with TestClient(create_app(_container(agent=agent))) as client:
        assert client.get(f"{API}/capabilities").json()["data"]["conversation_context"] is True
        headers = _accepted(client)

        def ask(body: dict[str, Any]) -> str:
            response = client.post(f"{API}/research/queries", json=body, headers=headers)
            assert response.status_code == 202, response.text
            query_id = response.json()["data"]["query_id"]
            for _ in range(200):  # one active question per session: wait for this one to finish
                state = client.get(f"{API}/research/queries/{query_id}", headers=headers).json()["data"]
                if state["status"] not in ("queued", "running"):
                    break
                time.sleep(0.01)
            return str(query_id)

        first = ask({"question": "What was the revenue?", "selected_ciks": READY[:1]})
        ask({"question": "What about its operating income?", "follow_up_of": first})
        ask({"question": "And its net income?", "follow_up_of": "conv-not-a-query-id"})
    assert [r.follow_up_of for r in agent.requests] == [None, UUID(first), None]
