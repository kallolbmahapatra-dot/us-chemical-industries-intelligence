"""One conformance suite for every ``QueryRunRepository`` (conventions §3).

Subclasses provide ``make_repo()`` and ``issuer`` (an ``IssuerRef`` whose row exists for a
database-backed repository, because ``answer_evidence.issuer_id`` references ``issuer``), and may
override ``make_session()`` (``query_run.session_id`` references ``chat_session``).
"""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID, uuid4

import pytest

from cii.agents.models import AnswerEvidenceRecord, QueryRunFinish, QueryRunRecord, QueryStepRecord
from cii.agents.repo import QueryRunRepository
from cii.contracts.agent import (
    CriticReport,
    Plan,
    PlanStep,
    QueryFilters,
    TimeScope,
    ToolCallRecord,
)
from cii.contracts.citations import Citation, CitationReport, CitationValidation
from cii.contracts.data_warning import DataWarning
from cii.contracts.enums import (
    CitationValidationStatus,
    CriticVerdict,
    ErrorCode,
    EvidenceKind,
    GraphNode,
    Intent,
    PlanSource,
    PolicyDecision,
    PromptStrategy,
    QueryStepStatus,
    RunStatus,
    ToolName,
    WarningCode,
)
from cii.contracts.errors import ErrorPayload, StorageError
from cii.contracts.ids import sha256_hex
from cii.contracts.issuer import IssuerRef
from tests.fakes.agents import T0


class QueryRunRepositoryConformance:
    issuer: IssuerRef

    def make_repo(self) -> QueryRunRepository:
        raise NotImplementedError

    def make_session(self) -> UUID:
        return uuid4()

    def run_record(self, *, session_id: UUID | None, created_offset_s: int = 0) -> QueryRunRecord:
        return QueryRunRecord(
            query_run_id=uuid4(),
            session_id=session_id,
            origin="ui",
            query_text_redacted="What did [REDACTED:EMAIL] ask?",
            query_sha256=sha256_hex("q"),
            scope_issuer_ids=[self.issuer.issuer_id],
            filters=QueryFilters(fiscal_years=[2025], include_amendments=False),
            prompt_strategy=PromptStrategy.P1,
            graph_version="g1",
            created_at=T0 + timedelta(seconds=created_offset_s),
        )

    def finish(self) -> QueryRunFinish:
        citation = Citation(
            citation_no=3, evidence_label="E2", kind=EvidenceKind.catalogue, issuer=self.issuer,
            accession_number=None, form=None, filing_date=None, report_period_end=None,
            section_code=None, section_title=None, sec_document_url=None, sec_filing_index_url=None,
            anchor_id=None, page_hint=None, chunk_id=None, fact_id=None, calc_id=None,
            catalogue_checked_at=T0,
            validation=CitationValidation(status=CitationValidationStatus.valid, checks={"V1": True}, errors=[]),
        )
        return QueryRunFinish(
            status=RunStatus.completed,
            scope_issuer_ids=[self.issuer.issuer_id],
            policy_decision=PolicyDecision.allow,
            intent=Intent.catalogue_question,
            plan=Plan(
                plan_version="plan.v1", intent=Intent.catalogue_question, target_ciks=[self.issuer.cik],
                time_scope=TimeScope(kind="any"),
                steps=[PlanStep(step_id="s1", tool="catalogue_lookup", args={"issuer_ciks": [self.issuer.cik], "include_availability": True}, purpose="entries")],
                answer_style="catalogue",
            ),
            plan_source=PlanSource.deterministic_fast_path,
            prompt_strategy=PromptStrategy.P1,
            prompt_versions={"synthesis": "synthesis.P1@v1#" + "a" * 64},
            model_id="fake-model",
            index_id=None,
            step_count=7,
            repair_count=0,
            tool_call_count=1,
            token_usage={"synthesis": {"prompt_tokens": 10, "completion_tokens": 5, "calls": 1, "estimated": True}},
            latency_ms=1234,
            answer_markdown="**Source facts**\n\n- Covered [1].",
            warnings=[DataWarning(code=WarningCode.STALE_AVAILABILITY, message="Stale.", issuer_id=self.issuer.issuer_id)],
            critic_report=CriticReport(
                verdict=CriticVerdict.passed,
                citation_report=CitationReport(citations=[citation], invalid_labels=[], uncited_sentences=[], unsupported_numbers=[], violations=[]),
                policy_findings=[], legal_language_findings=[], numeric_findings=[], repair_instructions=[],
                violation_digest=sha256_hex("[]"),
            ),
            error=None,
            trace_id="trace-1",
            completed_at=T0 + timedelta(seconds=2),
        )

    def evidence(self, run_id: UUID, label: str, *, cited: bool = False, number: int | None = None) -> AnswerEvidenceRecord:
        return AnswerEvidenceRecord(
            query_run_id=run_id, evidence_label=label, evidence_kind=EvidenceKind.catalogue,
            issuer_id=self.issuer.issuer_id, is_cited=cited, citation_no=number,
            validation_status="valid" if cited else None, validation_errors=["CITATION_URL_UNVERIFIED"] if cited else [],
        )

    def step(self, run_id: UUID, n: int, node: GraphNode = GraphNode.ingress) -> QueryStepRecord:
        return QueryStepRecord(
            query_run_id=run_id, step_no=n, node=node, status=QueryStepStatus.succeeded,
            started_at=T0 + timedelta(milliseconds=10 * n), duration_ms=5, input_digest=sha256_hex(str(n)),
            output_digest=None, llm_calls=n % 2,
            tool_calls=[ToolCallRecord(call_id="s1", tool=ToolName.catalogue_lookup, status="ok", duration_ms=3, error_code=None, result_ref="E1")] if node is GraphNode.executor else [],
            error_code=None,
        )

    def test_start_and_get_round_trip(self) -> None:
        repo = self.make_repo()
        record = self.run_record(session_id=None)
        repo.start(record)
        assert repo.get(record.query_run_id) == record
        assert repo.get(uuid4()) is None

    def test_start_is_idempotent(self) -> None:
        repo = self.make_repo()
        record = self.run_record(session_id=None)
        repo.start(record)
        repo.start(record.model_copy(update={"query_text_redacted": "changed"}))
        assert repo.get(record.query_run_id) == record

    def test_steps_are_inserted_once_and_read_in_order(self) -> None:
        repo = self.make_repo()
        record = self.run_record(session_id=None)
        repo.start(record)
        for n, node in ((2, GraphNode.policy_gate), (1, GraphNode.ingress), (3, GraphNode.executor)):
            repo.add_step(self.step(record.query_run_id, n, node))
        repo.add_step(self.step(record.query_run_id, 1, GraphNode.finalize))
        steps = repo.steps(record.query_run_id)
        assert [s.step_no for s in steps] == [1, 2, 3]
        assert steps[0].node is GraphNode.ingress
        assert steps[2] == self.step(record.query_run_id, 3, GraphNode.executor)

    def test_a_step_of_an_unknown_run_is_refused(self) -> None:
        repo = self.make_repo()
        with pytest.raises(StorageError):
            repo.add_step(self.step(uuid4(), 1))

    def test_finish_writes_final_columns_and_evidence_once(self) -> None:
        repo = self.make_repo()
        record = self.run_record(session_id=None)
        repo.start(record)
        rows = [self.evidence(record.query_run_id, "E10"), self.evidence(record.query_run_id, "E2", cited=True, number=1)]
        assert repo.finish(record.query_run_id, self.finish(), rows) is True
        stored = repo.get(record.query_run_id)
        assert stored is not None
        fin = self.finish()
        for name in QueryRunFinish.model_fields:
            assert getattr(stored, name) == getattr(fin, name), name
        assert stored.created_at == record.created_at
        assert [e.evidence_label for e in repo.evidence(record.query_run_id)] == ["E2", "E10"]
        assert repo.evidence(record.query_run_id)[0] == rows[1]
        again = self.finish().model_copy(update={"status": RunStatus.failed})
        assert repo.finish(record.query_run_id, again, [self.evidence(record.query_run_id, "E3")]) is False
        assert repo.get(record.query_run_id).status is RunStatus.completed  # type: ignore[union-attr]
        assert len(repo.evidence(record.query_run_id)) == 2
        assert repo.finish(uuid4(), self.finish(), []) is False

    def test_error_payload_round_trips(self) -> None:
        repo = self.make_repo()
        record = self.run_record(session_id=None)
        repo.start(record)
        error = ErrorPayload(code=ErrorCode.POLICY_REFUSED, retryable=False, user_message="Refused.", details={"template_key": "out_of_domain", "decision": "refuse_out_of_domain"})
        fin = self.finish().model_copy(update={"status": RunStatus.refused, "error": error, "critic_report": None, "plan": None})
        assert repo.finish(record.query_run_id, fin, [])
        assert repo.get(record.query_run_id).error == error  # type: ignore[union-attr]

    def test_session_listing_is_newest_first_limited_and_scoped(self) -> None:
        repo = self.make_repo()
        session, other = self.make_session(), self.make_session()
        records = [self.run_record(session_id=session, created_offset_s=i) for i in range(3)]
        for record in records:
            repo.start(record)
        repo.start(self.run_record(session_id=other))
        repo.start(self.run_record(session_id=None))
        listed = repo.list_for_session(session, limit=2)
        assert [r.query_run_id for r in listed] == [records[2].query_run_id, records[1].query_run_id]
        assert repo.list_for_session(uuid4()) == []
        assert repo.count_since(session, T0 + timedelta(seconds=1)) == 2
        assert repo.count_since(session, T0) == 3

    # --- the trace dashboard's reads (contract 1.4.0) ---------------------------------------------

    def test_recent_runs_are_newest_first_across_sessions_and_limited(self) -> None:
        repo = self.make_repo()
        session, other = self.make_session(), self.make_session()
        mine = self.run_record(session_id=session, created_offset_s=1)
        theirs = self.run_record(session_id=other, created_offset_s=3)
        unsessioned = self.run_record(session_id=None, created_offset_s=2)
        for record in (mine, theirs, unsessioned):
            repo.start(record)
        assert [r.query_run_id for r in repo.recent()] == [
            theirs.query_run_id, unsessioned.query_run_id, mine.query_run_id,
        ]
        assert [r.query_run_id for r in repo.recent(limit=1)] == [theirs.query_run_id]

    def test_steps_for_reads_many_runs_at_once_in_step_order(self) -> None:
        repo = self.make_repo()
        first, second, empty = (self.run_record(session_id=None, created_offset_s=i) for i in range(3))
        for record in (first, second, empty):
            repo.start(record)
        for n, node in ((2, GraphNode.executor), (1, GraphNode.ingress)):
            repo.add_step(self.step(first.query_run_id, n, node))
        repo.add_step(self.step(second.query_run_id, 1, GraphNode.ingress))
        unknown = uuid4()
        found = repo.steps_for([first.query_run_id, second.query_run_id, empty.query_run_id, unknown])
        assert set(found) == {first.query_run_id, second.query_run_id, empty.query_run_id, unknown}
        assert [s.step_no for s in found[first.query_run_id]] == [1, 2]
        assert found[first.query_run_id][1] == self.step(first.query_run_id, 2, GraphNode.executor)
        assert [s.node for s in found[second.query_run_id]] == [GraphNode.ingress]
        assert found[empty.query_run_id] == [] and found[unknown] == []
        assert repo.steps_for([]) == {}
