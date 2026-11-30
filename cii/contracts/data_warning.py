"""Data warning (F §4.8).

``DataWarning`` is used by the facts, calculation, retrieval, tool and answer contracts. It lives
in this leaf module so that none of them has to import ``cii.contracts.agent`` (which imports all
of them); ``cii.contracts.agent`` re-exports it.
"""

from __future__ import annotations

from uuid import UUID

from pydantic import Field

from cii.contracts.base import ContractModel, JsonScalar
from cii.contracts.enums import WarningCode


class DataWarning(ContractModel):
    code: WarningCode
    message: str = Field(max_length=300)
    issuer_id: UUID | None = None
    details: dict[str, JsonScalar] = Field(default_factory=dict)  # F §4.8: `= {}`


__all__ = ["DataWarning"]
