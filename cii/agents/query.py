"""``QueryRunQueryImpl``: the read side of persisted runs (F §2.9 ``QueryRunQuery``; I §11).

Every method is scoped to the session: a run of another session (or of no session) reads as
``None``, exactly like a run that does not exist, so a caller cannot probe other sessions' runs.

* ``summaries``: the session history, newest first (question = the stored redacted text).
* ``answer``: the stored answer of a finished run (``None`` while it is still running), rebuilt by
  ``envelope_from_records``.
* ``progress``: ``ProgressEvent``s reconstructed from ``query_step`` rows (``ingress`` and
  ``policy_gate`` form "checking scope"; the executor's tool calls decide whether "calculating"
  happened).

Issuer names for the summary scope come from the catalogue when one is injected; issuers it can
no longer resolve are omitted rather than invented.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from cii.agents.answer import envelope_from_records
from cii.agents.models import QueryRunRecord, QueryStepRecord
from cii.agents.prompts import RefusalTemplates
from cii.agents.repo import QueryRunRepository
from cii.catalogue.api import CatalogueQuery
from cii.contracts.agent import QUESTION_MAX_CHARS, AnswerEnvelope
from cii.contracts.app_views import ProgressEvent, ProgressStage, QueryRunSummary
from cii.contracts.enums import EvidenceKind, GraphNode, QueryStepStatus, RunStatus, ToolName
from cii.contracts.errors import CIIError
from cii.contracts.issuer import IssuerRef

_STATE = {
    QueryStepStatus.succeeded: "completed",
    QueryStepStatus.failed: "failed",
    QueryStepStatus.skipped: "skipped",
    QueryStepStatus.timed_out: "failed",
}
_STAGE = {
    GraphNode.planner: ProgressStage.planning,
    GraphNode.synthesizer: ProgressStage.writing,
    GraphNode.critic: ProgressStage.verifying_citations,
}
_CALC_TOOLS = (ToolName.calculate_metric, ToolName.compare_metrics)


def _elapsed(run: QueryRunRecord, at: datetime) -> int:
    return max(int((at - run.created_at).total_seconds() * 1000), 0)


def progress_from_steps(run: QueryRunRecord, steps: list[QueryStepRecord]) -> list[ProgressEvent]:
    events: list[ProgressEvent] = []

    def add(stage: ProgressStage, state: str, at: datetime) -> None:
        events.append(ProgressEvent(stage=stage, state=state, elapsed_ms=_elapsed(run, at)))  # type: ignore[arg-type]

    for step in steps:
        end = step.started_at.timestamp() + step.duration_ms / 1000
        finished = datetime.fromtimestamp(end, tz=step.started_at.tzinfo)
        state = _STATE[step.status]
        if step.node is GraphNode.ingress:
            add(ProgressStage.checking_scope, "started", step.started_at)
            if step.status is not QueryStepStatus.succeeded:
                add(ProgressStage.checking_scope, "failed", finished)
        elif step.node is GraphNode.policy_gate:
            add(ProgressStage.checking_scope, state, finished)
        elif step.node is GraphNode.executor:
            add(ProgressStage.retrieving_evidence, "started", step.started_at)
            calcs = [call for call in step.tool_calls if call.tool in _CALC_TOOLS]
            if calcs:
                add(ProgressStage.calculating, "started", step.started_at)
            add(ProgressStage.retrieving_evidence, state, finished)
            add(ProgressStage.calculating, state if calcs else "skipped", finished)
        elif step.node in _STAGE:
            add(_STAGE[step.node], "started", step.started_at)
            add(_STAGE[step.node], state, finished)
    return events


class QueryRunQueryImpl:
    """``QueryRunQuery`` over a ``QueryRunRepository``."""

    def __init__(
        self,
        repo: QueryRunRepository,
        *,
        templates: RefusalTemplates | None = None,
        catalogue: CatalogueQuery | None = None,
    ) -> None:
        self._repo = repo
        self._templates = templates or RefusalTemplates()
        self._catalogue = catalogue

    def _own(self, session_id: UUID, query_run_id: UUID) -> QueryRunRecord | None:
        run = self._repo.get(query_run_id)
        if run is None or run.session_id is None or run.session_id != session_id:
            return None
        return run

    def _scope(self, ids: list[UUID], cache: dict[UUID, IssuerRef | None]) -> list[IssuerRef]:
        refs: list[IssuerRef] = []
        for issuer_id in ids:
            if issuer_id not in cache:
                ref: IssuerRef | None = None
                if self._catalogue is not None:
                    try:
                        ref = self._catalogue.get_entry(issuer_id).issuer
                    except CIIError:
                        ref = None
                cache[issuer_id] = ref
            found = cache[issuer_id]
            if found is not None:
                refs.append(found)
        return refs

    def summaries(self, session_id: UUID, *, limit: int = 50) -> list[QueryRunSummary]:
        cache: dict[UUID, IssuerRef | None] = {}
        result: list[QueryRunSummary] = []
        for run in self._repo.list_for_session(session_id, limit=limit):
            evidence = self._repo.evidence(run.query_run_id) if run.status != "running" else []
            status = RunStatus.failed if run.status == "running" else RunStatus(run.status)
            if run.status == "running":
                status = RunStatus.failed if run.completed_at is not None else status
            result.append(
                QueryRunSummary(
                    query_run_id=run.query_run_id,
                    question=(run.query_text_redacted or "")[:QUESTION_MAX_CHARS],
                    asked_at=run.created_at,
                    status=status,
                    trace_id=run.trace_id,
                    scope=self._scope(list(run.scope_issuer_ids), cache),
                    citation_count=sum(1 for row in evidence if row.is_cited),
                    calculation_count=sum(
                        1 for row in evidence if row.evidence_kind is EvidenceKind.calculation
                    ),
                    warning_count=len(run.warnings),
                )
            )
        return result

    def answer(self, session_id: UUID, query_run_id: UUID) -> AnswerEnvelope | None:
        run = self._own(session_id, query_run_id)
        if run is None:
            return None
        return envelope_from_records(run, self._repo.evidence(query_run_id), self._templates)

    def progress(self, session_id: UUID, query_run_id: UUID) -> list[ProgressEvent] | None:
        run = self._own(session_id, query_run_id)
        if run is None:
            return None
        return progress_from_steps(run, self._repo.steps(query_run_id))


__all__ = ["QueryRunQueryImpl", "progress_from_steps"]
