"""Data warnings and agent-scope constants (F §4.8, D-35, D-37, J §5)."""

from __future__ import annotations

from typing import Final
from uuid import UUID

from pydantic import Field

from cii.contracts.enums import WarningCode
from cii.contracts.ids import ContractModel, JsonScalar

# Session selection limit: chat_session CHECK (cardinality(selected_issuer_ids) <= 5), D-35.
SELECTION_MAX_ISSUERS: Final = 5
# Industry research without a selection: all research-ready issuers, capped at 12 (D-37, H §5).
INDUSTRY_SCOPE_MAX_ISSUERS: Final = 12
# Research question limit (J §5, I §4.2 ingress).
QUESTION_MAX_CHARS: Final = 2000
# Standard disclaimer (I §4.7, J §5).
DISCLAIMER: Final = "Factual analysis of SEC filings. Not investment advice."


def industry_final_k(n_issuers: int) -> int:
    """`final_k = min(max(8, 2 × n_issuers), 24)` for industry research (H §5, I §4.3)."""
    return min(max(8, 2 * n_issuers), 24)


class DataWarning(ContractModel):
    code: WarningCode
    message: str = Field(max_length=300)
    issuer_id: UUID | None = None
    details: dict[str, JsonScalar] = Field(default_factory=dict)
