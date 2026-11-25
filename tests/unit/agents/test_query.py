"""QueryRunQueryImpl: session-scoped history, stored answers and progress (F §2.9; I §11)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from cii.agents.api import QueryRunQuery
from cii.agents.query import QueryRunQueryImpl
from cii.contracts.enums import RunStatus
from tests.fakes.agents import DOW, Harness, new_id, plan_json, retrieve_step

GOOD = "Dow Inc. reported net sales of $42.96 billion for fiscal 2025 [E1]."
PLAN = plan_json("risk_regulatory", [retrieve_step("s1", [DOW.cik])])


def setup() -> tuple[Harness, QueryRunQueryImpl, Any, Any, Any]:
    h = Harness(chat_script=[PLAN, GOOD])
    session = new_id()
    events: list[Any] = []
    completed = h.run("What are Dow's main risk factors?", session_id=session, on_progress=events.append)
    h.clock.advance(timedelta(seconds=5))
    refused = h.run("Should I buy Dow stock?", session_id=session)
    query = QueryRunQueryImpl(h.repo, catalogue=h.catalogue)
    return h, query, session, (completed, events), refused


def test_implements_the_protocol() -> None:
    _h, query, *_ = setup()
    assert isinstance(query, QueryRunQuery)


def test_summaries_are_newest_first_with_counts_and_redacted_questions() -> None:
    _h, query, session, (completed, _events), refused = setup()
    summaries = query.summaries(session)
    assert [s.query_run_id for s in summaries] == [refused.query_run_id, completed.query_run_id]
    assert summaries[1].status is RunStatus.completed and summaries[1].citation_count == 1
    assert summaries[1].scope == [DOW] and summaries[1].question == "What are Dow's main risk factors?"
    assert summaries[0].status is RunStatus.refused and summaries[0].citation_count == 0
    assert query.summaries(new_id()) == []


def test_stored_answer_rebuilds_text_citations_and_refusal() -> None:
    _h, query, session, (completed, _events), refused = setup()
    stored = query.answer(session, completed.query_run_id)
    assert stored is not None
    assert stored.answer_markdown == completed.answer_markdown
    assert stored.citations == completed.citations
    assert stored.warnings == completed.warnings and stored.disclaimer == completed.disclaimer
    assert stored.calculations == [] and stored.freshness == []  # not stored in the agent tables
    stored_refusal = query.answer(session, refused.query_run_id)
    assert stored_refusal is not None and stored_refusal.refusal == refused.refusal


def test_runs_of_another_session_read_as_none() -> None:
    _h, query, _session, (completed, _events), _refused = setup()
    other = new_id()
    assert query.answer(other, completed.query_run_id) is None
    assert query.progress(other, completed.query_run_id) is None
    assert query.answer(other, new_id()) is None


def test_runs_without_a_session_are_never_returned() -> None:
    h = Harness()
    env = h.run("Should I buy Dow stock?")
    query = QueryRunQueryImpl(h.repo)
    assert query.answer(new_id(), env.query_run_id) is None


def test_progress_is_reconstructed_from_query_steps_in_the_live_order() -> None:
    _h, query, session, (completed, events), _refused = setup()
    rebuilt = query.progress(session, completed.query_run_id)
    assert rebuilt is not None
    assert [(e.stage, e.state) for e in rebuilt] == [(e.stage, e.state) for e in events]
