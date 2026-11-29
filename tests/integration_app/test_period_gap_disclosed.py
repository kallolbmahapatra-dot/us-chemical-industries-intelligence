"""A question about a fiscal year that no cited annual report covers says so (closure pass 2026-11-29).

On the deployed application, asked what "Westlake's 2018 annual report" said about risk factors,
the model described the fiscal 2025 10-K (the only one indexed) as the 2018 report. Full stack: the
UI's API client over real HTTP/JSON, on the synthetic offline scenario (one fiscal 2025 10-K).
"""

from __future__ import annotations

from collections import deque
from pathlib import Path
from typing import Any

from api_contract.models import ResearchRequest
from app.api.client import VisitorSession
from tests.e2e_offline.scenario import CIK, SYNTHESIS
from tests.fakes.agents import plan_json, retrieve_step
from tests.integration_app.harness import full_stack


def _ask(tmp_path: Path, question: str) -> Any:
    plan = plan_json("risk_regulatory", [retrieve_step("s1", [CIK], query="environmental permits emissions")], ciks=[CIK])

    def configure(fakes: Any) -> None:
        fakes.chat._script = deque([plan, SYNTHESIS])

    with full_stack(tmp_path, configure=configure) as stack:
        visitor = VisitorSession()
        stack.client.accept_advisory(visitor, stack.client.get_advisory().data.version)
        run = stack.client.run_research(visitor, ResearchRequest(question=question, selected_ciks=[CIK]))
        return run.state.result


def test_the_missing_fiscal_year_is_a_missing_evidence_block(tmp_path: Path) -> None:
    result = _ask(tmp_path, "What did the company's 2018 annual report say about environmental permits?")
    assert result is not None and result.outcome == "answered" and result.citations
    missing = [b.text for b in result.blocks if b.kind == "missing_evidence"]
    assert any("fiscal 2018" in text and "no cited annual report covers it" in text for text in missing), missing


def test_no_block_when_the_cited_annual_report_is_the_year_asked(tmp_path: Path) -> None:
    result = _ask(tmp_path, "What did the company's fiscal 2025 annual report say about environmental permits?")
    assert result is not None and result.outcome == "answered"
    assert not any("no cited annual report covers it" in b.text for b in result.blocks)
