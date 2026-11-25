"""Finance-local value types and constants of ``cii.finance`` (F §4.5; H §11).

Nothing here crosses a module boundary: every shape that does is in ``cii.contracts`` (status
reasons are ``CalculationResult.reasons`` / ``CalculationTrace.reasons`` since contract 2.2.0).

* ``CalcInputLink`` -- a row of ``calculation_input`` (E §3.7), written only by ``repo.py``.
* ``ENGINE_VERSION`` -- the ``engine_version`` hashed into every ``calc_key``;
  ``ENGINE_CONTRACT`` -- the catalogue ``engine_contract`` this engine implements.
* ``ROLE_KEY`` -- the ``DataWarning.details`` key naming the input role a warning is about.

What this module does not do: arithmetic, selection or persistence.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final
from uuid import UUID

ENGINE_VERSION: Final = "cii.finance.engine/1.0.0"
# The catalogue's ``engine_contract`` this engine implements (major version of ENGINE_VERSION).
ENGINE_CONTRACT: Final = "cii.finance.engine/1"

# Key of ``DataWarning.details`` written by the engine for per-input warnings.
ROLE_KEY: Final = "role"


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


__all__ = ["ENGINE_CONTRACT", "ENGINE_VERSION", "ROLE_KEY", "CalcInputLink"]
