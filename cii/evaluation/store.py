"""PostgreSQL services of ``cii.evaluation`` (F §2.9; E §3.11, §3.14; L §3.4).

Every service here connects as ``cii_eval``, the only role with write privileges on the evaluation
tables (migration 0014). The database guards of 0014 are the enforcement boundary; this module
only adds fail-fast pre-checks (``cii.evaluation.freeze``) and maps the guards' SQLSTATEs
``CIE01`` … ``CIE06`` to the ``EVAL_*`` errors (``errors.error_from_sqlstate``). Nothing here
weakens, bypasses or duplicates a guard as a substitute for it.

``load_core_cases_into_database``
    Loads the 80 core cases (``evaluation_case``) from the frozen dataset and the owner-approved
    overlay, verbatim. Idempotent: identical rows are a no-op; any difference is refused (the case
    set is sealed by the first run or freeze, ``EVAL_CASES_SEALED``).

``PostgresFreezeService``
    ``FreezeService`` of F §2.9: insert-only freezes. The database computes the case/binding/gold
    digests and ``frozen_at``; this service computes ``config_hash`` from the frozen configuration
    (``sha256(canonical_json(frozen_config))``) and records the git commit.

``PostgresEvaluationRunner``
    ``EvaluationRunner`` of F §2.9: resolves the selection into the explicit ``case_ids`` list,
    pre-checks the held-out lock and the freeze, inserts the run as ``running`` (the guard
    re-checks everything), executes each case through a ``CaseExecutor`` and records one
    ``evaluation_result`` per case, then moves the run to its terminal status. What a case
    execution does (retrieval experiment, prompting baseline, agent) is the executor's concern;
    the runner records truthfully what the executor reports (K T-18 residual: the database cannot
    know what a process actually executed).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, Literal, Protocol, runtime_checkable
from uuid import UUID

from pydantic import JsonValue
from sqlalchemy import text
from sqlalchemy.engine import Connection, RowMapping

from cii.contracts.enums import ErrorCode, EvaluationFreezeKind, RunLifecycleStatus
from cii.contracts.errors import CIIError, StorageError
from cii.contracts.evaluation import (
    EvalRunSpec,
    EvalRunSummary,
    EvaluationFreezeRecord,
    FreezeSpec,
    FrozenConfigValue,
)
from cii.evaluation.dataset import CoreDataset, DatasetError, load_core_cases
from cii.evaluation.errors import SQLSTATE_TO_ERROR, EvaluationError, error_from_sqlstate
from cii.evaluation.freeze import config_hash, precheck_run, resolve_case_ids
from cii.platform.db import TransactionalDatabase

DataProvenance = Literal["synthetic_fixture", "frozen_corpus"]
_GIT_COMMIT: Final = re.compile(r"^[0-9a-f]{40}$")
# A placeholder digest: trg_eval_freeze_guard overwrites the three digests with its own values.
_DIGEST_PLACEHOLDER: Final = "0" * 64


def _check_git_commit(git_commit: str) -> str:
    if not _GIT_COMMIT.match(git_commit):
        raise ValueError("git_commit must be a 40-character lowercase hex commit id")
    return git_commit


@contextmanager
def eval_transaction(database: TransactionalDatabase) -> Iterator[Connection]:
    """One unit of work as ``cii_eval``; a guard SQLSTATE becomes its ``EVAL_*`` error.

    Any other database failure passes through unchanged (a sanitized ``StorageError``).
    """
    mapped: CIIError | None = None
    try:
        with database.transaction() as connection:
            yield connection
    except StorageError as exc:
        sqlstate = exc.details.get("sqlstate")
        if not isinstance(sqlstate, str) or sqlstate not in SQLSTATE_TO_ERROR:
            raise
        mapped = error_from_sqlstate(sqlstate)
    if mapped is not None:
        raise mapped


def _json(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str) else value


# --- evaluation_case ---------------------------------------------------------------------------

_CASE_COLUMNS: Final = (
    "case_id",
    "dataset_version",
    "category",
    "query_text",
    "expected_behavior",
    "gold_status",
    "required_evidence",
    "errata_version",
    "effective_required_evidence",
    "expected_policy_outcome",
    "scoring_profile",
    "binding_requirements",
    "errata_notes",
    "is_dev_subset",
    "dataset_sha256",
)
_JSON_CASE_COLUMNS: Final = frozenset(
    {"required_evidence", "effective_required_evidence", "binding_requirements"}
)


def core_case_rows(dataset_path: Path, overlay_path: Path) -> tuple[CoreDataset, list[dict[str, Any]]]:
    """The validated dataset and its ``evaluation_case`` rows (verbatim dataset fields)."""
    dataset = load_core_cases(dataset_path, overlay_path)
    raw = json.loads(dataset_path.read_bytes())
    overlay = json.loads(overlay_path.read_bytes())
    queries = {query["id"]: query for query in raw["queries"]}
    entries = {entry["case_id"]: entry for entry in overlay["cases"]}
    rows: list[dict[str, Any]] = []
    for case in dataset.cases:
        query, entry = queries[case.case_id], entries[case.case_id]
        rows.append(
            {
                "case_id": case.case_id,
                "dataset_version": dataset.dataset_version,
                "category": query["category"],
                "query_text": query["query"],
                "expected_behavior": query.get("expected_behavior", ""),
                "gold_status": query.get("gold_status", ""),
                "required_evidence": list(query.get("required_evidence", [])),
                "errata_version": dataset.errata_version,
                "effective_required_evidence": list(entry.get("effective_required_evidence", [])),
                "expected_policy_outcome": case.expected_policy_outcome,
                "scoring_profile": case.scoring_profile,
                "binding_requirements": dict(entry.get("binding_requirements") or {}),
                "errata_notes": entry.get("notes"),
                "is_dev_subset": case.is_dev_subset,
                "dataset_sha256": dataset.dataset_sha256,
            }
        )
    return dataset, rows


def load_core_cases_into_database(
    database: TransactionalDatabase, dataset_path: Path, overlay_path: Path
) -> int:
    """Insert the 80 core cases once; return the number inserted (0 when already identical).

    Refuses a partial or different existing case set instead of editing it.
    """
    _, rows = core_case_rows(dataset_path, overlay_path)
    columns = ", ".join(_CASE_COLUMNS)
    with eval_transaction(database) as connection:
        existing = {
            row["case_id"]: dict(row)
            for row in connection.execute(
                text(f"SELECT {columns} FROM cii.evaluation_case")
            ).mappings()
        }
        if existing:
            for row in rows:
                stored = existing.get(row["case_id"])
                if stored is None:
                    raise DatasetError("the stored case set differs from the dataset (missing case)")
                stored = {
                    key: (_json(value) if key in _JSON_CASE_COLUMNS else value)
                    for key, value in stored.items()
                }
                stored["dataset_sha256"] = str(stored["dataset_sha256"]).strip()
                if stored != row:
                    raise DatasetError(f"the stored case {row['case_id']} differs from the dataset")
            if len(existing) != len(rows):
                raise DatasetError("the stored case set differs from the dataset (extra cases)")
            return 0
        placeholders = ", ".join(
            f"CAST(:{name} AS jsonb)" if name in _JSON_CASE_COLUMNS else f":{name}"
            for name in _CASE_COLUMNS
        )
        statement = text(f"INSERT INTO cii.evaluation_case ({columns}) VALUES ({placeholders})")
        for row in rows:
            params = {
                key: (json.dumps(value) if key in _JSON_CASE_COLUMNS else value)
                for key, value in row.items()
            }
            connection.execute(statement, params)
    return len(rows)


@dataclass(frozen=True, slots=True)
class CaseSplit:
    """The loaded case set as the database sees it (``evaluation_case``)."""

    dataset_version: str
    errata_version: str
    dev_ids: tuple[str, ...]
    heldout_ids: tuple[str, ...]

    def is_dev(self, case_id: str) -> bool:
        return case_id in self.dev_ids


def read_case_split(database: TransactionalDatabase) -> CaseSplit:
    with eval_transaction(database) as connection:
        rows = connection.execute(
            text(
                "SELECT case_id, is_dev_subset, dataset_version, errata_version "
                "FROM cii.evaluation_case ORDER BY case_id"
            )
        ).all()
    if not rows:
        raise EvaluationError(ErrorCode.EVAL_SELECTION_INVALID, {"failure": "no_cases_loaded"})
    versions = {(row[2], row[3]) for row in rows}
    if len(versions) != 1:
        raise EvaluationError(ErrorCode.EVAL_SELECTION_INVALID, {"failure": "mixed_case_versions"})
    dataset_version, errata_version = versions.pop()
    return CaseSplit(
        dataset_version=str(dataset_version),
        errata_version=str(errata_version),
        dev_ids=tuple(row[0] for row in rows if row[1]),
        heldout_ids=tuple(row[0] for row in rows if not row[1]),
    )


# --- evaluation_freeze -------------------------------------------------------------------------

_FREEZE_COLUMNS: Final = (
    "freeze_id, freeze_kind, name, frozen_config, config_hash, selection_report_artifact_id, "
    "dev_run_ids, parent_freeze_id, supersedes_freeze_id, dataset_version, errata_version, "
    "binding_version, gold_version, case_set_digest, binding_set_digest, gold_set_digest, "
    "git_commit, frozen_by, frozen_at"
)
_SELECT_FREEZE: Final = text(
    f"SELECT {_FREEZE_COLUMNS} FROM cii.evaluation_freeze WHERE freeze_id = :freeze_id"
)
_INSERT_FREEZE: Final = text(
    "INSERT INTO cii.evaluation_freeze (freeze_kind, name, frozen_config, config_hash, "
    "selection_report_artifact_id, dev_run_ids, parent_freeze_id, supersedes_freeze_id, "
    "dataset_version, errata_version, binding_version, gold_version, case_set_digest, "
    "binding_set_digest, gold_set_digest, git_commit, frozen_by) VALUES (:freeze_kind, :name, "
    "CAST(:frozen_config AS jsonb), :config_hash, :selection_report_artifact_id, "
    "CAST(:dev_run_ids AS uuid[]), :parent_freeze_id, :supersedes_freeze_id, :dataset_version, "
    ":errata_version, :binding_version, :gold_version, :digest, :digest, :digest, :git_commit, "
    ":frozen_by) RETURNING freeze_id"
)


def _freeze_record(row: RowMapping) -> EvaluationFreezeRecord:
    data = dict(row)
    data["frozen_config"] = _json(data["frozen_config"])
    data["dev_run_ids"] = list(data["dev_run_ids"] or [])
    for key in ("config_hash", "case_set_digest", "binding_set_digest", "gold_set_digest"):
        data[key] = str(data[key]).strip()
    data["git_commit"] = str(data["git_commit"]).strip()
    return EvaluationFreezeRecord.model_validate(data)


def read_freeze(connection: Connection, freeze_id: UUID) -> EvaluationFreezeRecord | None:
    row = connection.execute(_SELECT_FREEZE, {"freeze_id": freeze_id}).mappings().first()
    return _freeze_record(row) if row is not None else None


class PostgresFreezeService:
    """``FreezeService`` (F §2.9) on ``cii.evaluation_freeze`` as ``cii_eval``."""

    def __init__(self, database: TransactionalDatabase, *, git_commit: str) -> None:
        self._db = database
        self._git_commit = _check_git_commit(git_commit)

    def freeze(self, spec: FreezeSpec) -> EvaluationFreezeRecord:
        if not spec.frozen_config:
            raise EvaluationError(ErrorCode.EVAL_SELECTION_INVALID, {"failure": "empty_frozen_config"})
        params = {
            "freeze_kind": spec.freeze_kind.value,
            "name": spec.name,
            "frozen_config": json.dumps(spec.frozen_config),
            "config_hash": config_hash(spec.frozen_config),
            "selection_report_artifact_id": spec.selection_report_artifact_id,
            "dev_run_ids": [str(run_id) for run_id in spec.dev_run_ids],
            "parent_freeze_id": spec.parent_freeze_id,
            "supersedes_freeze_id": spec.supersedes_freeze_id,
            "dataset_version": spec.dataset_version,
            "errata_version": spec.errata_version,
            "binding_version": spec.binding_version,
            "gold_version": spec.gold_version,
            "digest": _DIGEST_PLACEHOLDER,
            "git_commit": self._git_commit,
            "frozen_by": spec.frozen_by,
        }
        with eval_transaction(self._db) as connection:
            if spec.parent_freeze_id is not None:
                parent = read_freeze(connection, spec.parent_freeze_id)
                # L §1: a prompt freeze builds on the retrieval freeze, an agent freeze on either.
                if parent is None or parent.freeze_kind is spec.freeze_kind:
                    raise EvaluationError(
                        ErrorCode.EVAL_FREEZE_MISMATCH, {"failure": "parent_freeze"}
                    )
            freeze_id = connection.execute(_INSERT_FREEZE, params).scalar_one()
            record = read_freeze(connection, freeze_id)
        assert record is not None
        return record

    def get(self, freeze_id: UUID) -> EvaluationFreezeRecord:
        with eval_transaction(self._db) as connection:
            record = read_freeze(connection, freeze_id)
        if record is None:
            raise EvaluationError(ErrorCode.EVAL_FREEZE_MISMATCH, {"failure": "unknown_freeze"})
        return record


# --- evaluation_run / evaluation_result --------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RunConfiguration:
    """What an executor actually runs: its frozen fields, prompt versions and data provenance.

    ``frozen_fields`` are written to ``evaluation_run.frozen_fields`` when the run references a
    freeze (the database requires jsonb equality with the freeze's ``frozen_config``); their hash
    is the run's ``config_hash`` either way.
    """

    frozen_fields: Mapping[str, FrozenConfigValue]
    prompt_versions: Mapping[str, str] = field(default_factory=dict)
    provenance: DataProvenance = "synthetic_fixture"


@dataclass(frozen=True, slots=True)
class CaseContext:
    case_id: str
    eval_run_id: UUID
    is_dev: bool


@dataclass(frozen=True, slots=True)
class CaseOutcome:
    """One ``evaluation_result`` row as reported by the executor."""

    retrieval_metrics: Mapping[str, JsonValue] = field(default_factory=dict)
    answer_metrics: Mapping[str, JsonValue] = field(default_factory=dict)
    calc_metrics: Mapping[str, JsonValue] = field(default_factory=dict)
    policy_outcome: str | None = None
    policy_correct: bool | None = None
    failure_codes: tuple[str, ...] = ()
    latency_ms: int | None = None
    tokens: Mapping[str, JsonValue] = field(default_factory=dict)
    evidence_pack_id: UUID | None = None
    query_run_id: UUID | None = None
    executed: bool = True  # False: the case could not be executed (an operational failure)


@runtime_checkable
class CaseExecutor(Protocol):
    def configuration(self) -> RunConfiguration: ...

    def execute(self, case: CaseContext) -> CaseOutcome: ...


# L §6 operational failure codes for a case the executor could not finish.
_SYS_CODE: Final[Mapping[ErrorCode, str]] = {
    ErrorCode.LLM_TIMEOUT: "SYS-TIMEOUT",
    ErrorCode.GRAPH_DEADLINE_EXCEEDED: "SYS-TIMEOUT",
    ErrorCode.LLM_QUOTA_EXCEEDED: "SYS-QUOTA",
    ErrorCode.TOKEN_BUDGET_EXCEEDED: "SYS-QUOTA",
}

Summarizer = Callable[[Sequence[tuple[str, CaseOutcome]]], dict[str, JsonValue]]


def default_summary(outcomes: Sequence[tuple[str, CaseOutcome]]) -> dict[str, JsonValue]:
    """Counts only; protocol-specific metrics come from the protocol's own summarizer."""
    policy = [outcome.policy_correct for _, outcome in outcomes if outcome.policy_correct is not None]
    failures: dict[str, int] = {}
    for _, outcome in outcomes:
        for code in outcome.failure_codes:
            failures[code] = failures.get(code, 0) + 1
    return {
        "cases": len(outcomes),
        "executed": sum(1 for _, outcome in outcomes if outcome.executed),
        "not_executed": sum(1 for _, outcome in outcomes if not outcome.executed),
        "policy_scored": len(policy),
        "policy_correct": sum(1 for value in policy if value),
        "failure_codes": dict(sorted(failures.items())),
    }


_INSERT_RUN: Final = text(
    "INSERT INTO cii.evaluation_run (name, protocol, freeze_id, dataset_version, errata_version, "
    "binding_version, gold_version, corpus_manifest_id, index_id, chunker_id, retriever_mode, "
    "prompt_strategy, prompt_versions, model_id, decoding_config, case_selection, git_commit, "
    "config_hash, status, case_ids, frozen_fields) VALUES (:name, :protocol, :freeze_id, "
    ":dataset_version, :errata_version, :binding_version, :gold_version, :corpus_manifest_id, "
    ":index_id, :chunker_id, :retriever_mode, :prompt_strategy, CAST(:prompt_versions AS jsonb), "
    ":model_id, CAST(:decoding_config AS jsonb), :case_selection, :git_commit, :config_hash, "
    "'running', CAST(:case_ids AS text[]), CAST(:frozen_fields AS jsonb)) RETURNING eval_run_id"
)
_INSERT_RESULT: Final = text(
    "INSERT INTO cii.evaluation_result (eval_run_id, case_id, query_run_id, evidence_pack_id, "
    "retrieval_metrics, answer_metrics, calc_metrics, policy_outcome, policy_correct, "
    "failure_codes, latency_ms, tokens) VALUES (:eval_run_id, :case_id, :query_run_id, "
    ":evidence_pack_id, CAST(:retrieval_metrics AS jsonb), CAST(:answer_metrics AS jsonb), "
    "CAST(:calc_metrics AS jsonb), :policy_outcome, :policy_correct, "
    "CAST(:failure_codes AS text[]), :latency_ms, CAST(:tokens AS jsonb))"
)
_FINISH_RUN: Final = text(
    "UPDATE cii.evaluation_run SET status = :status, summary_metrics = CAST(:summary AS jsonb), "
    "results_artifact_id = :results_artifact_id WHERE eval_run_id = :eval_run_id"
)
_SELECT_RUN: Final = text(
    "SELECT eval_run_id, name, protocol, case_selection, case_ids, freeze_id, status, config_hash, "
    "git_commit, started_at, finished_at, summary_metrics, results_artifact_id "
    "FROM cii.evaluation_run WHERE eval_run_id = :eval_run_id"
)


def _run_summary(row: RowMapping) -> EvalRunSummary:
    data = dict(row)
    data["case_ids"] = list(data["case_ids"])
    data["summary_metrics"] = _json(data["summary_metrics"])
    data["config_hash"] = str(data["config_hash"]).strip()
    data["git_commit"] = str(data["git_commit"]).strip()
    return EvalRunSummary.model_validate(data)


def read_run(database: TransactionalDatabase, eval_run_id: UUID) -> EvalRunSummary:
    with eval_transaction(database) as connection:
        row = connection.execute(_SELECT_RUN, {"eval_run_id": eval_run_id}).mappings().first()
    if row is None:
        raise EvaluationError(ErrorCode.EVAL_SELECTION_INVALID, {"failure": "unknown_run"})
    return _run_summary(row)


def _failed_outcome(code: str) -> CaseOutcome:
    return CaseOutcome(failure_codes=(code,), executed=False)


class PostgresEvaluationRunner:
    """``EvaluationRunner`` (F §2.9) as ``cii_eval``; one executor per run."""

    def __init__(
        self,
        database: TransactionalDatabase,
        executor: CaseExecutor,
        *,
        git_commit: str,
        summarize: Summarizer = default_summary,
    ) -> None:
        self._db = database
        self._executor = executor
        self._git_commit = _check_git_commit(git_commit)
        self._summarize = summarize

    def run(self, spec: EvalRunSpec) -> EvalRunSummary:
        split = read_case_split(self._db)
        case_ids = resolve_case_ids(spec, dev_ids=split.dev_ids, heldout_ids=split.heldout_ids)
        configuration = self._executor.configuration()
        frozen_fields = dict(configuration.frozen_fields) if spec.freeze_id is not None else None
        freeze: EvaluationFreezeRecord | None = None
        if spec.freeze_id is not None:
            with eval_transaction(self._db) as connection:
                freeze = read_freeze(connection, spec.freeze_id)
        precheck_run(
            spec,
            resolved_case_ids=case_ids,
            heldout_ids=split.heldout_ids,
            frozen_fields=frozen_fields,
            freeze=freeze,
            errata_version=split.errata_version,
            dataset_version=split.dataset_version,
        )
        if (
            freeze is not None
            and "prompt_versions" in freeze.frozen_config
            and freeze.frozen_config["prompt_versions"] != dict(configuration.prompt_versions)
        ):
            raise EvaluationError(ErrorCode.EVAL_FREEZE_MISMATCH, {"failure": "prompt_versions"})
        params = {
            "name": spec.name,
            "protocol": spec.protocol.value,
            "freeze_id": spec.freeze_id,
            "dataset_version": split.dataset_version,
            "errata_version": split.errata_version,
            "binding_version": spec.binding_version,
            "gold_version": spec.gold_version,
            "corpus_manifest_id": spec.corpus_manifest_id,
            "index_id": spec.index_id,
            "chunker_id": spec.chunker_id,
            "retriever_mode": spec.retriever_mode.value if spec.retriever_mode else None,
            "prompt_strategy": spec.prompt_strategy.value if spec.prompt_strategy else None,
            "prompt_versions": json.dumps(dict(configuration.prompt_versions)),
            "model_id": spec.model_id,
            "decoding_config": json.dumps(spec.decoding_config),
            "case_selection": spec.case_selection.value,
            "git_commit": self._git_commit,
            "config_hash": config_hash(configuration.frozen_fields),
            "case_ids": list(case_ids),
            "frozen_fields": json.dumps(frozen_fields) if frozen_fields is not None else None,
        }
        with eval_transaction(self._db) as connection:
            eval_run_id = connection.execute(_INSERT_RUN, params).scalar_one()
        outcomes: list[tuple[str, CaseOutcome]] = []
        try:
            for case_id in case_ids:
                outcome = self._execute(case_id, eval_run_id, split)
                self._record(eval_run_id, case_id, outcome)
                outcomes.append((case_id, outcome))
        except BaseException:
            # The run must not stay ``running``; the original error is the one that matters.
            with suppress(CIIError):
                self._finish(eval_run_id, RunLifecycleStatus.failed, outcomes, configuration)
            raise
        executed = sum(1 for _, outcome in outcomes if outcome.executed)
        status = (
            RunLifecycleStatus.succeeded
            if executed == len(outcomes)
            else RunLifecycleStatus.failed
            if executed == 0
            else RunLifecycleStatus.partial
        )
        self._finish(eval_run_id, status, outcomes, configuration)
        return read_run(self._db, eval_run_id)

    def _execute(self, case_id: str, eval_run_id: UUID, split: CaseSplit) -> CaseOutcome:
        context = CaseContext(case_id=case_id, eval_run_id=eval_run_id, is_dev=split.is_dev(case_id))
        try:
            return self._executor.execute(context)
        except EvaluationError:
            raise  # a protocol violation stops the run; it is never recorded as a case failure
        except CIIError as exc:
            return _failed_outcome(_SYS_CODE.get(exc.code, "SYS-TOOL-ERROR"))
        except Exception:  # noqa: BLE001 - one failing case must not leave the run running
            return _failed_outcome("SYS-TOOL-ERROR")

    def _record(self, eval_run_id: UUID, case_id: str, outcome: CaseOutcome) -> None:
        with eval_transaction(self._db) as connection:
            connection.execute(
                _INSERT_RESULT,
                {
                    "eval_run_id": eval_run_id,
                    "case_id": case_id,
                    "query_run_id": outcome.query_run_id,
                    "evidence_pack_id": outcome.evidence_pack_id,
                    "retrieval_metrics": json.dumps(dict(outcome.retrieval_metrics)),
                    "answer_metrics": json.dumps(dict(outcome.answer_metrics)),
                    "calc_metrics": json.dumps(dict(outcome.calc_metrics)),
                    "policy_outcome": outcome.policy_outcome,
                    "policy_correct": outcome.policy_correct,
                    "failure_codes": list(outcome.failure_codes),
                    "latency_ms": outcome.latency_ms,
                    "tokens": json.dumps(dict(outcome.tokens)),
                },
            )

    def _finish(
        self,
        eval_run_id: UUID,
        status: RunLifecycleStatus,
        outcomes: Sequence[tuple[str, CaseOutcome]],
        configuration: RunConfiguration,
    ) -> None:
        summary = self._summarize(outcomes)
        summary["provenance"] = configuration.provenance
        with eval_transaction(self._db) as connection:
            connection.execute(
                _FINISH_RUN,
                {
                    "eval_run_id": eval_run_id,
                    "status": status.value,
                    "summary": json.dumps(summary),
                    "results_artifact_id": None,
                },
            )


_SELECT_RESULTS: Final = text(
    "SELECT case_id, query_run_id, evidence_pack_id, retrieval_metrics, answer_metrics, "
    "calc_metrics, policy_outcome, policy_correct, failure_codes, latency_ms, tokens, grades "
    "FROM cii.evaluation_result WHERE eval_run_id = :eval_run_id ORDER BY case_id"
)


def read_results(database: TransactionalDatabase, eval_run_id: UUID) -> list[dict[str, Any]]:
    """The stored results of a run (JSON columns decoded), ordered by case id."""
    with eval_transaction(database) as connection:
        rows = connection.execute(_SELECT_RESULTS, {"eval_run_id": eval_run_id}).mappings().all()
    decoded: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        for key in ("retrieval_metrics", "answer_metrics", "calc_metrics", "tokens", "grades"):
            item[key] = _json(item[key])
        item["failure_codes"] = list(item["failure_codes"])
        decoded.append(item)
    return decoded


def freeze_kind_of(database: TransactionalDatabase, freeze_id: UUID) -> EvaluationFreezeKind | None:
    with eval_transaction(database) as connection:
        record = read_freeze(connection, freeze_id)
    return record.freeze_kind if record is not None else None


__all__ = [
    "CaseContext",
    "CaseExecutor",
    "CaseOutcome",
    "CaseSplit",
    "DataProvenance",
    "PostgresEvaluationRunner",
    "PostgresFreezeService",
    "RunConfiguration",
    "core_case_rows",
    "default_summary",
    "eval_transaction",
    "freeze_kind_of",
    "load_core_cases_into_database",
    "read_case_split",
    "read_freeze",
    "read_results",
    "read_run",
]
