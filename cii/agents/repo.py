"""Persistence of research runs: ``query_run``, ``query_step``, ``answer_evidence`` (I §11; E §3.10).

``cii.agents`` is the only writer of these tables (F §1); the visitor-history retention job
(``cii.platform.retention``, ADR-0020) deletes from them and writes nothing. Writes follow the UI
role's privileges (E §3.13 / 0014): ``query_run`` INSERT + UPDATE, ``query_step`` and
``answer_evidence`` INSERT only, and never for evaluation-linked rows unless the caller connects as
``cii_eval``. Inserts are idempotent (``ON CONFLICT DO NOTHING``); ``finish`` updates a run only
while it is ``running``, so a finished run is never rewritten and its evidence is inserted once.

What is stored: the redacted question and its SHA-256, never the raw text; evidence identities and
citation data, never evidence text (I §11).

``PostgresQueryRunRepository`` uses SQLAlchemy Core ``text()`` with bound parameters only, inside
``TransactionalDatabase.transaction()``; driver errors leave as sanitized ``StorageError``.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Sequence
from datetime import datetime
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Row

from cii.agents.models import (
    AnswerEvidenceRecord,
    QueryRunFinish,
    QueryRunRecord,
    QueryStepRecord,
)
from cii.contracts.enums import ErrorCode
from cii.contracts.errors import StorageError
from cii.platform.db import TransactionalDatabase


@runtime_checkable
class QueryRunRepository(Protocol):
    def start(self, run: QueryRunRecord) -> None:
        """Insert the run row (status ``running``); a second insert of the same id is ignored."""
        ...

    def add_step(self, step: QueryStepRecord) -> None: ...

    def finish(
        self, query_run_id: UUID, fin: QueryRunFinish, evidence: list[AnswerEvidenceRecord]
    ) -> bool:
        """Write the final columns and the evidence rows; ``False`` if the run is not running."""
        ...

    def get(self, query_run_id: UUID) -> QueryRunRecord | None: ...

    def list_for_session(self, session_id: UUID, *, limit: int = 50) -> list[QueryRunRecord]:
        """Runs of the session, newest first."""
        ...

    def steps(self, query_run_id: UUID) -> list[QueryStepRecord]: ...

    def evidence(self, query_run_id: UUID) -> list[AnswerEvidenceRecord]: ...

    def recent(self, *, limit: int = 200) -> list[QueryRunRecord]:
        """The most recent runs of every session (newest first), for anonymous aggregates only."""
        ...

    def steps_for(self, query_run_ids: Sequence[UUID]) -> dict[UUID, list[QueryStepRecord]]:
        """The steps of several runs in one read, keyed by run, each list in step order."""
        ...

    def count_since(self, session_id: UUID, since: datetime) -> int:
        """Runs of the session created at or after ``since`` (session rate limit, I §4.2)."""
        ...


def _label_key(record: AnswerEvidenceRecord) -> int:
    return int(record.evidence_label[1:])


_FINISH_FIELDS = tuple(QueryRunFinish.model_fields)


class InMemoryQueryRunRepository:
    """``QueryRunRepository`` in process memory (unit tests, offline composition)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._runs: dict[UUID, QueryRunRecord] = {}
        self._steps: dict[UUID, dict[int, QueryStepRecord]] = {}
        self._evidence: dict[UUID, dict[str, AnswerEvidenceRecord]] = {}

    def start(self, run: QueryRunRecord) -> None:
        with self._lock:
            self._runs.setdefault(run.query_run_id, run)

    def add_step(self, step: QueryStepRecord) -> None:
        with self._lock:
            if step.query_run_id not in self._runs:
                raise _missing_run()
            self._steps.setdefault(step.query_run_id, {}).setdefault(step.step_no, step)

    def finish(
        self, query_run_id: UUID, fin: QueryRunFinish, evidence: list[AnswerEvidenceRecord]
    ) -> bool:
        with self._lock:
            run = self._runs.get(query_run_id)
            if run is None or run.status != "running":
                return False
            self._runs[query_run_id] = run.model_copy(
                update={name: getattr(fin, name) for name in _FINISH_FIELDS}
            )
            rows = self._evidence.setdefault(query_run_id, {})
            for record in evidence:
                rows.setdefault(record.evidence_label, record)
            return True

    def get(self, query_run_id: UUID) -> QueryRunRecord | None:
        with self._lock:
            return self._runs.get(query_run_id)

    def list_for_session(self, session_id: UUID, *, limit: int = 50) -> list[QueryRunRecord]:
        with self._lock:
            runs = [run for run in self._runs.values() if run.session_id == session_id]
        runs.sort(key=lambda run: (run.created_at, str(run.query_run_id)), reverse=True)
        return runs[: max(limit, 0)]

    def steps(self, query_run_id: UUID) -> list[QueryStepRecord]:
        with self._lock:
            steps = dict(self._steps.get(query_run_id, {}))
        return [steps[number] for number in sorted(steps)]

    def evidence(self, query_run_id: UUID) -> list[AnswerEvidenceRecord]:
        with self._lock:
            rows = list(self._evidence.get(query_run_id, {}).values())
        return sorted(rows, key=_label_key)

    def recent(self, *, limit: int = 200) -> list[QueryRunRecord]:
        with self._lock:
            runs = list(self._runs.values())
        runs.sort(key=lambda run: (run.created_at, str(run.query_run_id)), reverse=True)
        return runs[: max(limit, 0)]

    def steps_for(self, query_run_ids: Sequence[UUID]) -> dict[UUID, list[QueryStepRecord]]:
        return {run_id: self.steps(run_id) for run_id in query_run_ids}

    def count_since(self, session_id: UUID, since: datetime) -> int:
        with self._lock:
            return sum(
                1
                for run in self._runs.values()
                if run.session_id == session_id and run.created_at >= since
            )


def _missing_run() -> StorageError:
    return StorageError(
        ErrorCode.STORE_WRITE_FAILED,
        retryable=False,
        user_message="The research run record does not exist.",
        details={"table": "query_step"},
    )


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _dump(model: Any) -> str | None:
    return None if model is None else _json(model.model_dump(mode="json"))


_RUN_COLUMNS = (
    "query_run_id, session_id, origin, eval_run_id, case_id, query_text_redacted, query_sha256, "
    "scope_issuer_ids, filters, policy_decision, intent, plan, plan_source, prompt_strategy, "
    "prompt_versions, graph_version, model_id, index_id, status, step_count, repair_count, "
    "tool_call_count, token_usage, latency_ms, answer_markdown, warnings, critic_report, error, "
    "trace_id, created_at, completed_at"
)
_STEP_COLUMNS = (
    "query_run_id, step_no, node, status, started_at, duration_ms, input_digest, output_digest, "
    "llm_calls, tool_calls, error_code"
)
_EVIDENCE_COLUMNS = (
    "query_run_id, evidence_label, evidence_kind, chunk_id, index_id, fact_id, calc_id, issuer_id, "
    "filing_id, accession_number, form, filing_date, report_period_end, section_code, "
    "sec_document_url, sec_filing_index_url, locator, quote_excerpt, retrieval_scores, is_cited, "
    "citation_no, validation_status, validation_errors"
)

_INSERT_RUN = text(
    f"INSERT INTO cii.query_run ({_RUN_COLUMNS}) VALUES (:query_run_id, :session_id, :origin, "
    ":eval_run_id, :case_id, :query_text_redacted, :query_sha256, CAST(:scope_issuer_ids AS uuid[]), "
    "CAST(:filters AS jsonb), :policy_decision, :intent, CAST(:plan AS jsonb), :plan_source, "
    ":prompt_strategy, CAST(:prompt_versions AS jsonb), :graph_version, :model_id, :index_id, "
    ":status, :step_count, :repair_count, :tool_call_count, CAST(:token_usage AS jsonb), "
    ":latency_ms, :answer_markdown, CAST(:warnings AS jsonb), CAST(:critic_report AS jsonb), "
    "CAST(:error AS jsonb), :trace_id, :created_at, :completed_at) "
    "ON CONFLICT (query_run_id) DO NOTHING"
)
_INSERT_STEP = text(
    f"INSERT INTO cii.query_step ({_STEP_COLUMNS}) VALUES (:query_run_id, :step_no, :node, :status, "
    ":started_at, :duration_ms, :input_digest, :output_digest, :llm_calls, "
    "CAST(:tool_calls AS jsonb), :error_code) ON CONFLICT (query_run_id, step_no) DO NOTHING"
)
_FINISH_RUN = text(
    "UPDATE cii.query_run SET status = :status, scope_issuer_ids = CAST(:scope_issuer_ids AS uuid[]), "
    "policy_decision = :policy_decision, intent = :intent, plan = CAST(:plan AS jsonb), "
    "plan_source = :plan_source, prompt_strategy = :prompt_strategy, "
    "prompt_versions = CAST(:prompt_versions AS jsonb), model_id = :model_id, index_id = :index_id, "
    "step_count = :step_count, repair_count = :repair_count, tool_call_count = :tool_call_count, "
    "token_usage = CAST(:token_usage AS jsonb), latency_ms = :latency_ms, "
    "answer_markdown = :answer_markdown, warnings = CAST(:warnings AS jsonb), "
    "critic_report = CAST(:critic_report AS jsonb), error = CAST(:error AS jsonb), "
    "trace_id = :trace_id, completed_at = :completed_at "
    "WHERE query_run_id = :query_run_id AND status = 'running'"
)
_INSERT_EVIDENCE = text(
    f"INSERT INTO cii.answer_evidence ({_EVIDENCE_COLUMNS}) VALUES (:query_run_id, :evidence_label, "
    ":evidence_kind, :chunk_id, :index_id, :fact_id, :calc_id, :issuer_id, :filing_id, "
    ":accession_number, :form, :filing_date, :report_period_end, :section_code, "
    ":sec_document_url, :sec_filing_index_url, CAST(:locator AS jsonb), :quote_excerpt, "
    "CAST(:retrieval_scores AS jsonb), :is_cited, :citation_no, :validation_status, "
    "CAST(:validation_errors AS text[])) ON CONFLICT (query_run_id, evidence_label) DO NOTHING"
)
_SELECT_RUN = text(f"SELECT {_RUN_COLUMNS} FROM cii.query_run WHERE query_run_id = :query_run_id")
_SELECT_SESSION_RUNS = text(
    f"SELECT {_RUN_COLUMNS} FROM cii.query_run WHERE session_id = :session_id "
    "ORDER BY created_at DESC, query_run_id DESC LIMIT :limit"
)
_SELECT_STEPS = text(
    f"SELECT {_STEP_COLUMNS} FROM cii.query_step WHERE query_run_id = :query_run_id ORDER BY step_no"
)
_SELECT_RECENT_RUNS = text(
    f"SELECT {_RUN_COLUMNS} FROM cii.query_run ORDER BY created_at DESC, query_run_id DESC LIMIT :limit"
)
_SELECT_STEPS_FOR = text(
    f"SELECT {_STEP_COLUMNS} FROM cii.query_step WHERE query_run_id = ANY(CAST(:ids AS uuid[])) "
    "ORDER BY query_run_id, step_no"
)
_SELECT_EVIDENCE = text(
    f"SELECT {_EVIDENCE_COLUMNS} FROM cii.answer_evidence WHERE query_run_id = :query_run_id"
)
_COUNT_SINCE = text(
    "SELECT count(*) FROM cii.query_run WHERE session_id = :session_id AND created_at >= :since"
)


def _finish_params(query_run_id: UUID, fin: QueryRunFinish) -> dict[str, Any]:
    return {
        "query_run_id": query_run_id,
        "status": fin.status.value,
        "scope_issuer_ids": list(fin.scope_issuer_ids),
        "policy_decision": fin.policy_decision.value if fin.policy_decision else None,
        "intent": fin.intent.value if fin.intent else None,
        "plan": _dump(fin.plan),
        "plan_source": fin.plan_source.value if fin.plan_source else None,
        "prompt_strategy": fin.prompt_strategy.value if fin.prompt_strategy else None,
        "prompt_versions": _json(fin.prompt_versions),
        "model_id": fin.model_id,
        "index_id": fin.index_id,
        "step_count": fin.step_count,
        "repair_count": fin.repair_count,
        "tool_call_count": fin.tool_call_count,
        "token_usage": _json(fin.token_usage),
        "latency_ms": fin.latency_ms,
        "answer_markdown": fin.answer_markdown,
        "warnings": _json([w.model_dump(mode="json") for w in fin.warnings]),
        "critic_report": _dump(fin.critic_report),
        "error": _dump(fin.error),
        "trace_id": fin.trace_id,
        "completed_at": fin.completed_at,
    }


def _run_params(run: QueryRunRecord) -> dict[str, Any]:
    return {
        "query_run_id": run.query_run_id,
        "session_id": run.session_id,
        "origin": run.origin,
        "eval_run_id": run.eval_run_id,
        "case_id": run.case_id,
        "query_text_redacted": run.query_text_redacted,
        "query_sha256": run.query_sha256,
        "scope_issuer_ids": list(run.scope_issuer_ids),
        "filters": _dump(run.filters),
        "policy_decision": run.policy_decision.value if run.policy_decision else None,
        "intent": run.intent.value if run.intent else None,
        "plan": _dump(run.plan),
        "plan_source": run.plan_source.value if run.plan_source else None,
        "prompt_strategy": run.prompt_strategy.value if run.prompt_strategy else None,
        "prompt_versions": _json(run.prompt_versions),
        "graph_version": run.graph_version,
        "model_id": run.model_id,
        "index_id": run.index_id,
        "status": str(run.status),
        "step_count": run.step_count,
        "repair_count": run.repair_count,
        "tool_call_count": run.tool_call_count,
        "token_usage": _json(run.token_usage),
        "latency_ms": run.latency_ms,
        "answer_markdown": run.answer_markdown,
        "warnings": _json([w.model_dump(mode="json") for w in run.warnings]),
        "critic_report": _dump(run.critic_report),
        "error": _dump(run.error),
        "trace_id": run.trace_id,
        "created_at": run.created_at,
        "completed_at": run.completed_at,
    }


def _run_from_row(row: Row[Any]) -> QueryRunRecord:
    data = dict(row._mapping)
    data["scope_issuer_ids"] = list(data["scope_issuer_ids"] or [])
    data["query_sha256"] = str(data["query_sha256"]).strip()
    return QueryRunRecord.model_validate(data)


def _step_from_row(row: Row[Any]) -> QueryStepRecord:
    data = dict(row._mapping)
    data["input_digest"] = str(data["input_digest"]).strip()
    if data["output_digest"] is not None:
        data["output_digest"] = str(data["output_digest"]).strip()
    return QueryStepRecord.model_validate(data)


def _evidence_from_row(row: Row[Any]) -> AnswerEvidenceRecord:
    data = dict(row._mapping)
    if data["accession_number"] is not None:
        data["accession_number"] = str(data["accession_number"]).strip()
    data["validation_errors"] = list(data["validation_errors"] or [])
    return AnswerEvidenceRecord.model_validate(data)


class PostgresQueryRunRepository:
    """``QueryRunRepository`` on PostgreSQL (bound parameters only)."""

    def __init__(self, database: TransactionalDatabase) -> None:
        self._database = database

    def start(self, run: QueryRunRecord) -> None:
        with self._database.transaction() as connection:
            connection.execute(_INSERT_RUN, _run_params(run))

    def add_step(self, step: QueryStepRecord) -> None:
        params = {
            "query_run_id": step.query_run_id,
            "step_no": step.step_no,
            "node": step.node.value,
            "status": step.status.value,
            "started_at": step.started_at,
            "duration_ms": step.duration_ms,
            "input_digest": step.input_digest,
            "output_digest": step.output_digest,
            "llm_calls": step.llm_calls,
            "tool_calls": _json([call.model_dump(mode="json") for call in step.tool_calls]),
            "error_code": step.error_code,
        }
        with self._database.transaction() as connection:
            connection.execute(_INSERT_STEP, params)

    def finish(
        self, query_run_id: UUID, fin: QueryRunFinish, evidence: list[AnswerEvidenceRecord]
    ) -> bool:
        with self._database.transaction() as connection:
            updated = connection.execute(_FINISH_RUN, _finish_params(query_run_id, fin)).rowcount
            if updated != 1:
                return False
            for record in evidence:
                connection.execute(_INSERT_EVIDENCE, _evidence_params(record))
            return True

    def get(self, query_run_id: UUID) -> QueryRunRecord | None:
        with self._database.transaction() as connection:
            row = connection.execute(_SELECT_RUN, {"query_run_id": query_run_id}).first()
        return None if row is None else _run_from_row(row)

    def list_for_session(self, session_id: UUID, *, limit: int = 50) -> list[QueryRunRecord]:
        if limit <= 0:
            return []
        with self._database.transaction() as connection:
            rows = connection.execute(
                _SELECT_SESSION_RUNS, {"session_id": session_id, "limit": limit}
            ).all()
        return [_run_from_row(row) for row in rows]

    def steps(self, query_run_id: UUID) -> list[QueryStepRecord]:
        with self._database.transaction() as connection:
            rows = connection.execute(_SELECT_STEPS, {"query_run_id": query_run_id}).all()
        return [_step_from_row(row) for row in rows]

    def evidence(self, query_run_id: UUID) -> list[AnswerEvidenceRecord]:
        with self._database.transaction() as connection:
            rows = connection.execute(_SELECT_EVIDENCE, {"query_run_id": query_run_id}).all()
        return sorted((_evidence_from_row(row) for row in rows), key=_label_key)

    def recent(self, *, limit: int = 200) -> list[QueryRunRecord]:
        if limit <= 0:
            return []
        with self._database.transaction() as connection:
            rows = connection.execute(_SELECT_RECENT_RUNS, {"limit": limit}).all()
        return [_run_from_row(row) for row in rows]

    def steps_for(self, query_run_ids: Sequence[UUID]) -> dict[UUID, list[QueryStepRecord]]:
        found: dict[UUID, list[QueryStepRecord]] = {run_id: [] for run_id in query_run_ids}
        if not query_run_ids:
            return found
        with self._database.transaction() as connection:
            rows = connection.execute(
                _SELECT_STEPS_FOR, {"ids": [str(run_id) for run_id in query_run_ids]}
            ).all()
        for row in rows:
            step = _step_from_row(row)
            found.setdefault(step.query_run_id, []).append(step)
        return found

    def count_since(self, session_id: UUID, since: datetime) -> int:
        with self._database.transaction() as connection:
            value = connection.execute(
                _COUNT_SINCE, {"session_id": session_id, "since": since}
            ).scalar_one()
        return int(value)


def _evidence_params(record: AnswerEvidenceRecord) -> dict[str, Any]:
    return {
        "query_run_id": record.query_run_id,
        "evidence_label": record.evidence_label,
        "evidence_kind": record.evidence_kind.value,
        "chunk_id": record.chunk_id,
        "index_id": record.index_id,
        "fact_id": record.fact_id,
        "calc_id": record.calc_id,
        "issuer_id": record.issuer_id,
        "filing_id": record.filing_id,
        "accession_number": record.accession_number,
        "form": record.form,
        "filing_date": record.filing_date,
        "report_period_end": record.report_period_end,
        "section_code": record.section_code,
        "sec_document_url": record.sec_document_url,
        "sec_filing_index_url": record.sec_filing_index_url,
        "locator": _json(record.locator),
        "quote_excerpt": record.quote_excerpt,
        "retrieval_scores": None if record.retrieval_scores is None else _json(record.retrieval_scores),
        "is_cited": record.is_cited,
        "citation_no": record.citation_no,
        "validation_status": record.validation_status,
        "validation_errors": list(record.validation_errors),
    }


__all__ = ["InMemoryQueryRunRepository", "PostgresQueryRunRepository", "QueryRunRepository"]
