"""Public interface of ``cii.evaluation`` (F §2.9; M §3 row 11).

``FreezeService`` and ``EvaluationRunner`` are the database-backed services of F §2.9. Their
PostgreSQL implementations (``store.PostgresFreezeService``, ``store.PostgresEvaluationRunner``)
connect as ``cii_eval`` and rely on the migration 0014 guards (the enforcement boundary, verified
by EV-I-02). The binding and gold tooling (``golds``), the evidence-pack writer (``packs``), the
P1-P3 prompting baseline (``baseline``), the production ranked retriever of the experiment grid
(``adapters``) and the LIN-01 / LIN-03 checks (``lineage``) are re-exported with the pure harness
functions (dataset loading, metrics, pre-checks, selection rules, the retrieval grid and the
robustness custody rules), so that other modules reach them through this API only. Running any
of them on real data needs the M5 frozen corpus, the frozen bindings and golds and provider
access; on synthetic fixtures their results are harness evidence only.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable
from uuid import UUID

from cii.contracts.evaluation import (
    EvalRunSpec,
    EvalRunSummary,
    EvaluationFreezeRecord,
    FreezeSpec,
)
from cii.evaluation.adapters import CaseScope, HybridRankedRetriever
from cii.evaluation.baseline import (
    BaselineCase,
    BaselineExecutor,
    DecodingConfig,
    baseline_summary,
    deterministic_policy_gate,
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
from cii.evaluation.golds import (
    BindingFile,
    GoldFile,
    GoldFileError,
    PostgresGoldService,
    check_gold_freeze,
    read_binding_file,
    read_gold_file,
    validate_binding_file,
    validate_gold_file,
    verify_spans,
)
from cii.evaluation.lineage import (
    CitationLineageAuditor,
    RebuildComparison,
    compare_index_rebuild,
    sample_citations,
)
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
from cii.evaluation.packs import EvidencePackDraft, PostgresEvidencePackWriter, build_pack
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
from cii.evaluation.store import (
    CaseContext,
    CaseExecutor,
    CaseOutcome,
    PostgresEvaluationRunner,
    PostgresFreezeService,
    RunConfiguration,
    load_core_cases_into_database,
)


@runtime_checkable
class FreezeService(Protocol):
    def freeze(self, spec: FreezeSpec) -> EvaluationFreezeRecord: ...

    def get(self, freeze_id: UUID) -> EvaluationFreezeRecord: ...


@runtime_checkable
class EvaluationRunner(Protocol):
    def run(self, spec: EvalRunSpec) -> EvalRunSummary: ...


if TYPE_CHECKING:  # static proof that the PostgreSQL services satisfy the F §2.9 Protocols
    _freeze_service: type[FreezeService] = PostgresFreezeService
    _runner: type[EvaluationRunner] = PostgresEvaluationRunner


__all__ = [
    "SEALED_DATASET_SHA256",
    "SEALED_DEV_SUBSET",
    "SQLSTATE_TO_ERROR",
    "BaselineCase",
    "BaselineExecutor",
    "BindingFile",
    "CalcGold",
    "CalcObservation",
    "CaseContext",
    "CaseExecutor",
    "CaseOutcome",
    "CaseScope",
    "CitationLineageAuditor",
    "CoreDataset",
    "DatasetError",
    "DecodingConfig",
    "EvaluationCase",
    "EvaluationError",
    "EvaluationRunner",
    "EvidencePackDraft",
    "FreezeService",
    "GoldFile",
    "GoldFileError",
    "GoldSpan",
    "HybridRankedRetriever",
    "PolicyObservation",
    "PostgresEvaluationRunner",
    "PostgresEvidencePackWriter",
    "PostgresFreezeService",
    "PostgresGoldService",
    "RankedRetriever",
    "RebuildComparison",
    "RetrievalExperimentCase",
    "RetrievedSpan",
    "RunConfiguration",
    "aggregate_retrieval",
    "assert_dev_case_ids",
    "assert_selectable_runs",
    "authorize_final_run",
    "baseline_summary",
    "build_pack",
    "calc_correct",
    "category_status",
    "check_gold_freeze",
    "citation_validity",
    "compare_index_rebuild",
    "config_hash",
    "deterministic_policy_gate",
    "error_from_sqlstate",
    "is_robustness_run",
    "load_core_cases",
    "load_core_cases_into_database",
    "load_supplemental_case_ids",
    "paired_bootstrap",
    "policy_metrics",
    "precheck_run",
    "proportion",
    "read_binding_file",
    "read_gold_file",
    "reanchor",
    "render_selection_report",
    "resolve_case_ids",
    "run_dev_grid",
    "run_heldout_confirmation",
    "sample_citations",
    "score_retrieval_case",
    "select_prompt_strategy",
    "select_retrieval",
    "sign_test",
    "spans_from_result",
    "validate_binding_file",
    "validate_cases",
    "validate_gold_file",
    "verify_spans",
    "wilson_interval",
]
