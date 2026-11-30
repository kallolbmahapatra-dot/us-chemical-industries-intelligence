"""Runner pre-checks of the held-out lock and the freeze (L §3.4; F §2.9; N EV-U-05).

These checks let ``EvaluationRunner`` fail fast before it writes anything. They are **not** the
security boundary: migration 0014 (``trg_eval_run_guard`` and friends, E §3.14) enforces the same
rules for every role and write path, and its SQLSTATEs are mapped by ``errors.error_from_sqlstate``.

``resolve_case_ids`` turns a selection into the explicit case list that every run stores (C-08).
``precheck_run`` then applies, in the database's order:

1. ``EVAL_SELECTION_INVALID`` — unknown or duplicate case ids, a custom list on a non-custom
   selection, frozen fields without a freeze, or a run whose name marks it as a robustness run
   (QU-D-11 rule H9: tier D runs are only allowed with the ``qr-`` prefix on dev cases);
2. ``EVAL_HELDOUT_LOCKED`` — any held-out case selected without ``freeze_id``;
3. ``EVAL_FREEZE_MISMATCH`` — the referenced freeze is unknown, of another kind than the protocol
   needs, its own ``config_hash`` does not match its frozen configuration, or its versions,
   frozen configuration, column-backed values (chunker, retriever mode, prompt strategy, model,
   index) or ``decoding_config`` differ from the run's. ``prompt_versions`` is compared by the
   database only (it is not a field of ``EvalRunSpec``).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Final

from cii.contracts.enums import (
    CaseSelection,
    ErrorCode,
    EvaluationFreezeKind,
    EvaluationProtocol,
)
from cii.contracts.evaluation import EvalRunSpec, EvaluationFreezeRecord, FrozenConfigValue
from cii.contracts.ids import canonical_json, sha256_hex
from cii.evaluation.errors import EvaluationError

ROBUSTNESS_RUN_PREFIX: Final = "qr-"

# The freeze kind a protocol's held-out/all runs must reference (L §1, §3.4).
FREEZE_KIND_FOR: Final[Mapping[EvaluationProtocol, EvaluationFreezeKind]] = {
    EvaluationProtocol.retrieval_experiment: EvaluationFreezeKind.retrieval,
    EvaluationProtocol.prompt_baseline: EvaluationFreezeKind.prompt_baseline,
    EvaluationProtocol.agent: EvaluationFreezeKind.agent,
}


def config_hash(frozen_config: Mapping[str, FrozenConfigValue]) -> str:
    """``sha256(canonical_json(frozen_config))`` — the value stored on the freeze (0011)."""
    return sha256_hex(canonical_json(dict(frozen_config)))


def is_robustness_run(name: str) -> bool:
    """Robustness runs carry the ``qr-`` name prefix (QU-D-11, H9); matched case-insensitively."""
    return name.strip().lower().startswith(ROBUSTNESS_RUN_PREFIX)


def resolve_case_ids(
    spec: EvalRunSpec, *, dev_ids: Sequence[str], heldout_ids: Sequence[str]
) -> list[str]:
    """The explicit, ordered case list of a selection (stored in ``evaluation_run.case_ids``)."""
    known = set(dev_ids) | set(heldout_ids)
    if set(dev_ids) & set(heldout_ids):
        raise EvaluationError(ErrorCode.EVAL_SELECTION_INVALID, {"failure": "split_overlap"})
    selection = spec.case_selection
    if selection is CaseSelection.dev:
        return sorted(dev_ids)
    if selection is CaseSelection.heldout:
        return sorted(heldout_ids)
    if selection is CaseSelection.all:
        return sorted(known)
    assert spec.case_ids is not None  # EvalRunSpec guarantees it for custom
    if len(set(spec.case_ids)) != len(spec.case_ids):
        raise EvaluationError(ErrorCode.EVAL_SELECTION_INVALID, {"failure": "duplicate_case_id"})
    unknown = sorted(set(spec.case_ids) - known)
    if unknown:
        raise EvaluationError(
            ErrorCode.EVAL_SELECTION_INVALID,
            {"failure": "unknown_case_id", "unknown": ",".join(unknown)},
        )
    return list(spec.case_ids)


def precheck_run(
    spec: EvalRunSpec,
    *,
    resolved_case_ids: Sequence[str],
    heldout_ids: Sequence[str],
    frozen_fields: Mapping[str, FrozenConfigValue] | None,
    freeze: EvaluationFreezeRecord | None,
    errata_version: str,
    dataset_version: str,
) -> None:
    """Raise the first ``EVAL_*`` violation of a run about to be written; return if none."""
    heldout = set(heldout_ids)
    if not resolved_case_ids:
        raise EvaluationError(ErrorCode.EVAL_SELECTION_INVALID, {"failure": "empty_selection"})
    if frozen_fields is not None and spec.freeze_id is None:
        raise EvaluationError(
            ErrorCode.EVAL_SELECTION_INVALID, {"failure": "frozen_fields_without_freeze"}
        )
    selected_heldout = sorted(set(resolved_case_ids) & heldout)
    # QU-D-11 rule H9 / tier D: dev cases only, never a freeze reference, never held-out.
    if is_robustness_run(spec.name) and (selected_heldout or spec.freeze_id is not None):
        raise EvaluationError(
            ErrorCode.EVAL_SELECTION_INVALID, {"failure": "robustness_run_outside_dev"}
        )
    if selected_heldout and spec.freeze_id is None:
        raise EvaluationError(
            ErrorCode.EVAL_HELDOUT_LOCKED,
            {"heldout_selected": len(selected_heldout), "first": selected_heldout[0]},
        )
    if spec.freeze_id is None:
        return
    if freeze is None or freeze.freeze_id != spec.freeze_id:
        raise EvaluationError(ErrorCode.EVAL_FREEZE_MISMATCH, {"failure": "unknown_freeze"})
    if config_hash(freeze.frozen_config) != freeze.config_hash:
        raise EvaluationError(ErrorCode.EVAL_FREEZE_MISMATCH, {"failure": "freeze_config_hash"})
    expected_kind = FREEZE_KIND_FOR[spec.protocol]
    if freeze.freeze_kind is not expected_kind:
        raise EvaluationError(
            ErrorCode.EVAL_FREEZE_MISMATCH,
            {"failure": "freeze_kind", "expected": expected_kind.value},
        )
    versions = {
        "dataset_version": (dataset_version, freeze.dataset_version),
        "errata_version": (errata_version, freeze.errata_version),
        "binding_version": (spec.binding_version, freeze.binding_version),
        "gold_version": (spec.gold_version, freeze.gold_version),
    }
    for name, (run_value, frozen_value) in versions.items():
        if run_value != frozen_value:
            raise EvaluationError(ErrorCode.EVAL_FREEZE_MISMATCH, {"failure": name})
    if frozen_fields is None or dict(frozen_fields) != dict(freeze.frozen_config):
        raise EvaluationError(ErrorCode.EVAL_FREEZE_MISMATCH, {"failure": "frozen_fields"})
    if config_hash(frozen_fields) != freeze.config_hash:
        raise EvaluationError(ErrorCode.EVAL_FREEZE_MISMATCH, {"failure": "config_hash"})
    column_values: Mapping[str, object] = {
        "chunker_id": spec.chunker_id,
        "retriever_mode": spec.retriever_mode.value if spec.retriever_mode else None,
        "prompt_strategy": spec.prompt_strategy.value if spec.prompt_strategy else None,
        "model_id": spec.model_id,
        "index_id": spec.index_id,
    }
    for column, value in column_values.items():
        if column in freeze.frozen_config and freeze.frozen_config[column] != value:
            raise EvaluationError(
                ErrorCode.EVAL_FREEZE_MISMATCH, {"failure": "column", "column": column}
            )
    if "decoding_config" in freeze.frozen_config and canonical_json(
        freeze.frozen_config["decoding_config"]
    ) != canonical_json(spec.decoding_config):
        raise EvaluationError(ErrorCode.EVAL_FREEZE_MISMATCH, {"failure": "decoding_config"})


__all__ = [
    "FREEZE_KIND_FOR",
    "ROBUSTNESS_RUN_PREFIX",
    "config_hash",
    "is_robustness_run",
    "precheck_run",
    "resolve_case_ids",
]
