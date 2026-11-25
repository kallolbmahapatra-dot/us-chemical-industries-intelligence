"""Public interface of ``cii.retrieval`` (F §2.8): hybrid retrieval and citations.

Retrieval writes no table and never follows instructions found in text (F §1).
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable
from uuid import UUID

from cii.contracts.calc import CalculationResult
from cii.contracts.citations import CandidateCitation, CitationReport, DraftAnswer
from cii.contracts.retrieval import EvidenceItem, RetrievalRequest, RetrievalResult


@runtime_checkable
class HybridRetriever(Protocol):
    def retrieve(self, req: RetrievalRequest) -> RetrievalResult: ...


@runtime_checkable
class CitationBuilder(Protocol):
    def build(self, draft: DraftAnswer, evidence: list[EvidenceItem]) -> list[CandidateCitation]: ...


@runtime_checkable
class CitationValidator(Protocol):
    def validate(
        self,
        draft: DraftAnswer,
        candidates: list[CandidateCitation],
        evidence: list[EvidenceItem],
        calculations: list[CalculationResult],
        scope_issuer_ids: list[UUID],
    ) -> CitationReport: ...


__all__ = ["CitationBuilder", "CitationValidator", "HybridRetriever"]
