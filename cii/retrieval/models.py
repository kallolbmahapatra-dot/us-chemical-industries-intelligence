"""Retrieval-local shapes (contract candidates; F §4.7).

``RetrievalDiagnostics`` (contracts) has no place for the integrity counters that retrieval must
report rather than hide, and ``RetrievedChunk`` carries no chunk-level ``sec_document_url``. Until
the contracts owner adds them, ``RetrievalOutcome`` returns them next to the contract result.
"""

from __future__ import annotations

from pydantic import Field

from cii.contracts.base import ContractModel
from cii.contracts.enums import ErrorCode, WarningCode
from cii.contracts.retrieval import RetrievalResult


class RetrievalDropCounts(ContractModel):
    """Points retrieval refused to use, by reason (every one counted, none silently trusted)."""

    malformed_point: int = Field(0, ge=0)
    invalid_payload: int = Field(0, ge=0)
    id_mismatch: int = Field(0, ge=0)
    inactive_status: int = Field(0, ge=0)
    text_hash_mismatch: int = Field(0, ge=0)  # sha256(text) != text_sha256: integrity alarm
    registry_mismatch: int = Field(0, ge=0)  # payload disagrees with the filing registry
    out_of_scope: int = Field(0, ge=0)  # no request-scope issuer in the point's issuer_ids
    irrelevant: int = Field(0, ge=0)  # failed the H §6 relevance rule
    issuer_name_fallback: int = Field(0, ge=0)  # no registry/catalogue name; CIK label used

    @property
    def integrity_alarms(self) -> int:
        return (
            self.id_mismatch + self.text_hash_mismatch + self.registry_mismatch + self.out_of_scope
        )


class RetrievalOutcome(ContractModel):
    """``HybridRetriever.retrieve`` result plus what the contract cannot carry yet."""

    result: RetrievalResult
    drops: RetrievalDropCounts
    errors: list[ErrorCode] = Field(default_factory=list)  # RETRIEVAL_EMPTY / _INSUFFICIENT
    warnings: list[WarningCode] = Field(default_factory=list)  # EVIDENCE_BROADENED


__all__ = ["RetrievalDropCounts", "RetrievalOutcome"]
