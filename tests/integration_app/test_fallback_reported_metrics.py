"""A reported figure for a named fiscal year is calculated, whatever the planner model does (closure pass).

Since 2026-12-02 such a question is planned deterministically (``cii.agents.planning.financial_plan``):
the model planner is not called, so it cannot fail. These tests first covered the deterministic
fallback that ran after a failed model plan; they now check the same plans, values and disclosures on
the deterministic fast path.

Live runs on 2026-11-29: the deployed planner model's JSON plan failed validation in 14 of 45 planned
runs, and the deterministic fallback recognised only calculated metrics (margins, growth). "Compare
total revenue and net income of Dow and Eastman for fiscal year 2025" was then answered from filing
text, and Eastman's figures, held as XBRL facts, were reported as "not provided". Full stack, offline
scenario: FY2025 Revenues 4,567,000,000 and NetIncomeLoss 456,700,000 (tests/e2e_offline/scenario.py).
"""

from __future__ import annotations

from collections import deque
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from api_contract.models import ResearchRequest
from app.api.client import VisitorSession
from cii.contracts.enums import PlanSource
from tests.e2e_offline.scenario import CIK
from tests.integration_app.harness import full_stack


def test_reported_revenue_and_net_income_are_calculated_without_the_model_planner(tmp_path: Path) -> None:
    def configure(fakes: Any) -> None:
        # no planner call: the only model call is the synthesis, which cites the two calculations
        fakes.chat._script = deque([
            "Revenue for FY2025 was USD 4,567.0 million [E1]. Net income for FY2025 was USD 456.7 million [E2].",
        ])

    with full_stack(tmp_path, configure=configure) as stack:
        visitor = VisitorSession()
        stack.client.accept_advisory(visitor, stack.client.get_advisory().data.version)
        question = "What were the company's revenue and net income in fiscal 2025?"
        run = stack.client.run_research(visitor, ResearchRequest(question=question, selected_ciks=[CIK]))
        result = run.state.result
        assert result is not None
        record = stack.app.query_runs.get(UUID(result.trace_id))
        assert record is not None and record.plan_source is PlanSource.deterministic_fast_path
        assert record.plan is not None
        assert [(s.tool, s.args["metric_id"]) for s in record.plan.steps] == [
            ("calculate_metric", "revenue_fy"), ("calculate_metric", "net_income_fy"),
        ]
        values = {c.metric_id: Decimal(str(c.value)) for c in result.calculations if c.value is not None}
        assert values == {"revenue_fy": Decimal(4567000000), "net_income_fy": Decimal(456700000)}
        assert all(c.status == "ok" and c.cik == CIK for c in result.calculations)


def test_every_fiscal_year_named_is_calculated_and_a_missing_one_is_disclosed(tmp_path: Path) -> None:
    """Deployment readiness pass 2026-11-29 (L08 shape): "revenue in fiscal 2018, and how does it
    compare with fiscal 2025?" planned fiscal 2018 only. Both years are calculated now. The offline
    scenario holds fiscal 2025 facts only: fiscal 2025 has its value, and fiscal 2018 is stated as not
    calculated (a missing-evidence statement), never shown as a value or zero, never left out silently."""
    def configure(fakes: Any) -> None:
        fakes.chat._script = deque([
            "Revenue for FY2025 was USD 4,567.0 million [E1].",
        ])

    with full_stack(tmp_path, configure=configure) as stack:
        visitor = VisitorSession()
        stack.client.accept_advisory(visitor, stack.client.get_advisory().data.version)
        question = "What was the company's revenue in fiscal 2018, and how does it compare with fiscal 2025?"
        run = stack.client.run_research(visitor, ResearchRequest(question=question, selected_ciks=[CIK]))
        result = run.state.result
        assert result is not None and result.outcome == "answered"
        record = stack.app.query_runs.get(UUID(result.trace_id))
        assert record is not None and record.plan_source is PlanSource.deterministic_fast_path
        assert record.plan is not None
        assert [(s.tool, s.args["metric_id"], s.args["period"].get("fiscal_year")) for s in record.plan.steps] == [
            ("calculate_metric", "revenue_fy", 2018), ("calculate_metric", "revenue_fy", 2025),
        ]
        assert [(c.status, Decimal(str(c.value)), c.period.fiscal_year if c.period else None) for c in result.calculations] == [
            ("ok", Decimal(4567000000), 2025)
        ]
        missing = [b.text for b in result.blocks if b.kind == "missing_evidence"]
        assert any("fiscal 2018: not calculated" in text and "not available" in text for text in missing), missing
        assert not any("2018" in b.text for b in result.blocks if b.kind == "calculation")
