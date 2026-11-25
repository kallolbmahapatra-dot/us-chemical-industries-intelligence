"""Finance-local value types and the contract candidates of ``cii.finance`` (F §4.5; H §11).

Nothing here crosses a module boundary today: every type that does is in ``cii.contracts``. The
shapes below are what ``cii.finance`` needs and the contracts do not provide yet. They are listed
for the owner of ``cii/contracts/`` as **contract candidates**:

1. ``CalcReason`` -- a machine-readable reason for a non-``ok`` status. H §11.3 names the
   reasons with ``ErrorCode`` values (``CALC_MISSING_INPUT``, ``CALC_PERIOD_MISMATCH``,
   ``CALC_DIVISION_BY_ZERO``, ``FACTS_CONFLICT`` ...) but ``CalculationResult`` carries only
   ``DataWarning`` values, whose ``code`` is a ``WarningCode``. Until ``CalculationResult`` gains
   a ``reasons: list[CalcReason]`` field (or ``WarningCode`` gains the missing members), the
   engine records each reason as a ``DataWarning`` whose ``details["reason_code"]`` is the
   ``ErrorCode`` value (see ``REASON_WARNING_CODE``); ``reasons_of`` reads them back.
2. ``CalcInputLink`` -- a row of ``calculation_input`` (E §3.7). It is what the repository
   writes; nothing outside ``cii.finance`` reads it yet.

What this module does not do: arithmetic, selection or persistence.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final
from uuid import UUID

from cii.contracts.base import ContractModel
from cii.contracts.calc import CalculationResult
from cii.contracts.data_warning import DataWarning
from cii.contracts.enums import ErrorCode, WarningCode

ENGINE_VERSION: Final = "cii.finance.engine/1.0.0"
# The catalogue's ``engine_contract`` this engine implements (major version of ENGINE_VERSION).
ENGINE_CONTRACT: Final = "cii.finance.engine/1"

# Keys of ``DataWarning.details`` written by the engine.
REASON_CODE_KEY: Final = "reason_code"
ROLE_KEY: Final = "role"


class CalcReason(ContractModel):
    """Contract candidate: why a calculation has no value (H §11.3)."""

    code: ErrorCode
    role: str | None = None


# The ``WarningCode`` under which each H §11.3 reason is recorded until ``CalcReason`` is part of
# the contract. Three reasons have no matching warning code; they use the closest one with a
# message of their own (``engine._REASON_MESSAGES``) and are flagged as contract candidates.
REASON_WARNING_CODE: Final[dict[ErrorCode, WarningCode]] = {
    ErrorCode.CALC_MISSING_INPUT: WarningCode.FACTS_MISSING,
    ErrorCode.CALC_UNIT_MISMATCH: WarningCode.NON_USD_UNITS,
    ErrorCode.CALC_NOT_MEANINGFUL: WarningCode.NEGATIVE_DENOMINATOR,
    ErrorCode.CALC_PERIOD_MISMATCH: WarningCode.FACTS_MISSING,  # no warning code (candidate)
    ErrorCode.FACTS_CONFLICT: WarningCode.FACTS_MISSING,  # no warning code (candidate)
    ErrorCode.CALC_DIVISION_BY_ZERO: WarningCode.NEGATIVE_DENOMINATOR,  # no code (candidate)
}


def reasons_of(warnings: list[DataWarning] | CalculationResult) -> list[CalcReason]:
    """The reasons recorded in a result's warnings, in order."""
    items = warnings.warnings if isinstance(warnings, CalculationResult) else warnings
    found: list[CalcReason] = []
    for item in items:
        code = item.details.get(REASON_CODE_KEY)
        if isinstance(code, str):
            role = item.details.get(ROLE_KEY)
            found.append(
                CalcReason(code=ErrorCode(code), role=role if isinstance(role, str) else None)
            )
    return found


@dataclass(frozen=True, slots=True)
class CalcInputLink:
    """One row of ``calculation_input``: exactly one of ``fact_id`` and ``input_calc_id``."""

    role: str
    fact_id: UUID | None = None
    input_calc_id: UUID | None = None

    def __post_init__(self) -> None:
        # DDL ck_one_input.
        if (self.fact_id is None) == (self.input_calc_id is None):
            raise ValueError("exactly one of fact_id and input_calc_id must be set")


__all__ = [
    "ENGINE_CONTRACT",
    "ENGINE_VERSION",
    "REASON_CODE_KEY",
    "REASON_WARNING_CODE",
    "ROLE_KEY",
    "CalcInputLink",
    "CalcReason",
    "reasons_of",
]
