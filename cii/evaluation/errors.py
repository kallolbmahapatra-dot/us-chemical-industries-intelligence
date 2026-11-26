"""Evaluation errors and the database SQLSTATE mapping (conventions §3.7; E §3.14; F §2.9).

Migration 0014 raises ``CIE01`` … ``CIE06``; ``EvaluationRunner`` maps them to the ``EVAL_*`` codes
and treats every one as non-retryable (an ``eval_run`` job fails without retry).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from cii.contracts.base import JsonScalar
from cii.contracts.enums import ErrorCode
from cii.contracts.errors import CIIError

SQLSTATE_TO_ERROR: Final[Mapping[str, ErrorCode]] = {
    "CIE01": ErrorCode.EVAL_HELDOUT_LOCKED,
    "CIE02": ErrorCode.EVAL_FREEZE_MISMATCH,
    "CIE03": ErrorCode.EVAL_IMMUTABLE,
    "CIE04": ErrorCode.EVAL_CASES_SEALED,
    "CIE05": ErrorCode.EVAL_FREEZE_TAMPERED,
    "CIE06": ErrorCode.EVAL_SELECTION_INVALID,
}

_MESSAGES: Final[Mapping[ErrorCode, str]] = {
    ErrorCode.EVAL_HELDOUT_LOCKED: "Held-out cases can only be scored under a recorded freeze.",
    ErrorCode.EVAL_FREEZE_MISMATCH: "The run configuration differs from the referenced freeze.",
    ErrorCode.EVAL_IMMUTABLE: "Frozen evaluation data cannot be changed.",
    ErrorCode.EVAL_CASES_SEALED: "The evaluation case set is sealed.",
    ErrorCode.EVAL_FREEZE_TAMPERED: "Frozen evaluation data changed after the freeze.",
    ErrorCode.EVAL_SELECTION_INVALID: "The evaluation case selection is invalid.",
}


class EvaluationError(CIIError):
    """An evaluation-protocol violation. Never retryable (F §2.9)."""

    def __init__(self, code: ErrorCode, details: Mapping[str, JsonScalar] | None = None) -> None:
        if code not in _MESSAGES:
            raise ValueError(f"{code.value} is not an evaluation error code")
        super().__init__(code, retryable=False, user_message=_MESSAGES[code], details=details)


def error_from_sqlstate(sqlstate: str, details: Mapping[str, JsonScalar] | None = None) -> CIIError:
    """The ``EVAL_*`` error of a database guard SQLSTATE; ``KeyError`` for any other SQLSTATE."""
    code = SQLSTATE_TO_ERROR.get(sqlstate)
    if code is None:
        raise KeyError(f"{sqlstate} is not an evaluation guard SQLSTATE")
    return EvaluationError(code, {"sqlstate": sqlstate, **dict(details or {})})


__all__ = ["SQLSTATE_TO_ERROR", "EvaluationError", "error_from_sqlstate"]
