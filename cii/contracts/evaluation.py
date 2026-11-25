"""Evaluation runs and freezes (F §4.9, R2-01, C-08; E §3.11, §3.14; L §3.4).

The database guards of E §3.14 are the enforcement boundary for the held-out lock; the
validators here only let the runner fail fast on what a spec alone can show.
``EvalRunSummary`` is referenced by F §2.9 without a definition and mirrors the
``evaluation_run`` columns a caller needs after a run.
"""

from __future__ import annotations

from uuid import UUID

from pydantic import AwareDatetime, Field, JsonValue, model_validator

from cii.contracts.base import ContractModel, JsonScalar
from cii.contracts.enums import (
    CaseSelection,
    EvaluationFreezeKind,
    EvaluationProtocol,
    PromptStrategy,
    RetrieverMode,
    RunLifecycleStatus,
)
from cii.contracts.ids import IndexId, Sha256

FrozenConfigValue = JsonScalar | list[JsonScalar] | dict[str, JsonScalar]


class FreezeSpec(ContractModel):
    freeze_kind: EvaluationFreezeKind
    name: str
    # C-08: pinned, completely frozen sets
    dataset_version: str
    errata_version: str
    binding_version: str
    gold_version: str
    frozen_config: dict[str, FrozenConfigValue]  # the kind's frozen fields (L §3.4)
    selection_report_artifact_id: UUID | None
    dev_run_ids: list[UUID]
    parent_freeze_id: UUID | None = None
    supersedes_freeze_id: UUID | None = None
    frozen_by: str


class EvaluationFreezeRecord(FreezeSpec):
    """Row of ``evaluation_freeze``; the digests and ``frozen_at`` are set by the database."""

    freeze_id: UUID
    config_hash: Sha256
    git_commit: str
    frozen_at: AwareDatetime
    case_set_digest: Sha256
    binding_set_digest: Sha256
    gold_set_digest: Sha256


class EvalRunSpec(ContractModel):
    name: str
    protocol: EvaluationProtocol
    case_selection: CaseSelection
    # required iff case_selection == custom; the runner always stores the resolved list in
    # evaluation_run.case_ids (C-08)
    case_ids: list[str] | None = None
    # must equal the freeze's when freeze_id is set (database guard)
    binding_version: str
    gold_version: str
    # required for heldout/all, and for custom lists containing held-out cases
    freeze_id: UUID | None = None
    corpus_manifest_id: UUID
    index_id: IndexId | None
    chunker_id: str | None
    retriever_mode: RetrieverMode | None
    prompt_strategy: PromptStrategy | None
    model_id: str | None
    decoding_config: dict[str, JsonScalar]

    @model_validator(mode="after")
    def _selection_rules(self) -> EvalRunSpec:
        custom = self.case_selection is CaseSelection.custom
        if custom != (self.case_ids is not None):
            raise ValueError("case_ids is set if and only if case_selection is custom")
        if custom and not self.case_ids:
            raise ValueError("a custom selection names at least one case")
        # DDL ck_heldout_needs_freeze. A custom list containing a held-out case also needs a
        # freeze, but only the database (trg_eval_run_guard) knows which cases are held out.
        if self.case_selection in (CaseSelection.heldout, CaseSelection.all) and (
            self.freeze_id is None
        ):
            raise ValueError("heldout and all selections need freeze_id")
        return self


class EvalRunSummary(ContractModel):
    """Result of ``EvaluationRunner.run``: the ``evaluation_run`` row after the run."""

    eval_run_id: UUID
    name: str
    protocol: EvaluationProtocol
    case_selection: CaseSelection
    case_ids: list[str] = Field(min_length=1)  # the resolved selection
    freeze_id: UUID | None
    status: RunLifecycleStatus
    config_hash: Sha256
    git_commit: str
    started_at: AwareDatetime
    finished_at: AwareDatetime | None
    summary_metrics: dict[str, JsonValue]
    results_artifact_id: UUID | None


__all__ = [
    "EvalRunSpec",
    "EvalRunSummary",
    "EvaluationFreezeRecord",
    "FreezeSpec",
    "FrozenConfigValue",
]
