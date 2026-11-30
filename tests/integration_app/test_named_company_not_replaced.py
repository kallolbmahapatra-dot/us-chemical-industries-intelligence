"""A question that names a catalogued company which no longer reports is never answered about another.

Closure pass 2026-11-29 (review finding F1). With nothing selected, mention resolution over the
whole catalogue used to drop issuers that no longer report before matching names. A company the
visitor named was then either invisible (the question was answered from an industry scope of other
companies) or replaced by a reporting issuer whose name is a prefix of it. Both answered about the
wrong company. Now the named issuer stays a mention and the question is not answered.

Full stack: the UI's API client over real HTTP/JSON against the production composition root, on the
synthetic offline scenario (one research-ready issuer, Synthetic Polymers Corp).
"""

from __future__ import annotations

from collections import deque
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from api_contract.models import ResearchRequest
from app.api.client import VisitorSession
from cii.catalogue.models import IssuerRecord
from cii.contracts.enums import IndustryClassification, SecReportingStatus
from tests.e2e_offline.scenario import CIK, SYNTHESIS
from tests.fakes.agents import plan_json, retrieve_step
from tests.integration_app.harness import full_stack

NAMED_CIK = "0000777001"


@pytest.mark.parametrize(
    ("name", "status", "question"),
    [
        # a deregistered company whose name shares nothing with a reporting issuer
        (
            "ACME LEGACY CHEMICALS INC",
            SecReportingStatus.deregistered,
            "What environmental risks does Acme Legacy Chemicals describe?",
        ),
        # an inactive company whose name begins with a reporting issuer's name ("Synthetic Polymers")
        (
            "SYNTHETIC POLYMERS GASES CO",
            SecReportingStatus.inactive,
            "What environmental risks does Synthetic Polymers Gases describe?",
        ),
    ],
)
def test_a_named_company_that_no_longer_reports_is_not_replaced(
    tmp_path: Path, name: str, status: SecReportingStatus, question: str
) -> None:
    # If the question reached planning, this script would answer it about the research-ready issuer.
    plan = plan_json("risk_regulatory", [retrieve_step("s1", [CIK], query="environmental permits emissions")], ciks=[CIK])

    def configure(fakes: Any) -> None:
        fakes.chat._script = deque([plan, SYNTHESIS])

    with full_stack(tmp_path, configure=configure) as stack:
        now = datetime(2026, 1, 1, tzinfo=UTC)
        stack.app.catalogue_repo.save_issuer(
            IssuerRecord(
                issuer_id=uuid4(), cik=NAMED_CIK, current_name=name, first_seen_at=now, last_seen_at=now,
                sec_reporting_status=status, classification=IndustryClassification.core,
            )
        )
        mentions = stack.app.catalogue.resolve_mentions(question, [])
        assert [m.issuer.cik for m in mentions] == [NAMED_CIK]  # the company the visitor named

        visitor = VisitorSession()
        stack.client.accept_advisory(visitor, stack.client.get_advisory().data.version)
        run = stack.client.run_research(visitor, ResearchRequest(question=question, selected_ciks=[]))
        result = run.state.result
        assert result is not None
        assert result.outcome != "answered"
        assert result.context.effective == []  # no other company was put in its place
        assert result.blocks == [] and result.citations == []
        assert result.abstention is not None and result.abstention.reason == "no_research_ready_issuer"
