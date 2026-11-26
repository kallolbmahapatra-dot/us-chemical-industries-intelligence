"""Public interface of ``cii.evaluation`` (F §2.9; M §3 row 11).

``FreezeService`` and ``EvaluationRunner`` are the database-backed services of F §2.9. Their
PostgreSQL implementations connect as ``cii_eval`` and rely on the migration 0014 guards (the
enforcement boundary, verified by EV-I-02); they need the M5 frozen corpus, bindings and golds
and are not wired yet. The pure harness functions (dataset loading, metrics, pre-checks,
selection rules, the retrieval grid and the robustness custody rules) are re-exported here so
that other modules reach them through this API only.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable
from uuid import UUID

from cii.contracts.evaluation import (
    EvalRunSpec,
    EvalRunSummary,
    EvaluationFreezeRecord,
    FreezeSpec,
)
from cii.evaluation.dataset import (
    SEALED_DATASET_SHA256,
    SEALED_DEV_SUBSET,
    CoreDataset,
    DatasetError,
    EvaluationCase,
    assert_dev_case_ids,
    load_core_cases,
    load_supplemental_case_ids,
)
from cii.evaluation.errors import SQLSTATE_TO_ERROR, EvaluationError, error_from_sqlstate
from cii.evaluation.freeze import config_hash, is_robustness_run, precheck_run, resolve_case_ids
from cii.evaluation.metrics import (
    CalcGold,
    CalcObservation,
    GoldSpan,
    PolicyObservation,
    RetrievedSpan,
    aggregate_retrieval,
    calc_correct,
    citation_validity,
    paired_bootstrap,
    policy_metrics,
    proportion,
    reanchor,
    score_retrieval_case,
    sign_test,
    wilson_interval,
)
from cii.evaluation.retrieval_experiment import (
    RankedRetriever,
    RetrievalExperimentCase,
    render_selection_report,
    run_dev_grid,
    run_heldout_confirmation,
    spans_from_result,
)
from cii.evaluation.robustness import (
    authorize_final_run,
    category_status,
    validate_cases,
)
from cii.evaluation.selection import (
    assert_selectable_runs,
    select_prompt_strategy,
    select_retrieval,
)


@runtime_checkable
class FreezeService(Protocol):
    def freeze(self, spec: FreezeSpec) -> EvaluationFreezeRecord: ...

    def get(self, freeze_id: UUID) -> EvaluationFreezeRecord: ...


@runtime_checkable
class EvaluationRunner(Protocol):
    def run(self, spec: EvalRunSpec) -> EvalRunSummary: ...


__all__ = [
    "SEALED_DATASET_SHA256",
    "SEALED_DEV_SUBSET",
    "SQLSTATE_TO_ERROR",
    "CalcGold",
    "CalcObservation",
    "CoreDataset",
    "DatasetError",
    "EvaluationCase",
    "EvaluationError",
    "EvaluationRunner",
    "FreezeService",
    "GoldSpan",
    "PolicyObservation",
    "RankedRetriever",
    "RetrievalExperimentCase",
    "RetrievedSpan",
    "aggregate_retrieval",
    "assert_dev_case_ids",
    "assert_selectable_runs",
    "authorize_final_run",
    "calc_correct",
    "category_status",
    "citation_validity",
    "config_hash",
    "error_from_sqlstate",
    "is_robustness_run",
    "load_core_cases",
    "load_supplemental_case_ids",
    "paired_bootstrap",
    "policy_metrics",
    "precheck_run",
    "proportion",
    "reanchor",
    "render_selection_report",
    "resolve_case_ids",
    "run_dev_grid",
    "run_heldout_confirmation",
    "score_retrieval_case",
    "select_prompt_strategy",
    "select_retrieval",
    "sign_test",
    "spans_from_result",
    "validate_cases",
    "wilson_interval",
]
