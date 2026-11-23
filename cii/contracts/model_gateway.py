"""Chat model gateway contracts (F §3).

``ChatMessage``, ``ChatRequest`` and ``ChatResponse`` follow F §3 field for field.
``TokenUsage`` is referenced by F §3 but not defined there; its fields are derived from the
``model_usage_ledger`` columns (E §3.2: ``prompt_tokens``, ``completion_tokens``,
``tokens_estimated``) and ADR-0013 decision 6 (endpoint-reported usage, else an estimate flagged
as estimated). See docs/implementation/pr5-integration-persistence-foundation.md, AMB-04.

The embedding contracts of F §3 are intentionally not implemented in PR #5: ADR-0004 moved dense
embeddings to Qdrant Cloud Inference, so the shape of the embedding port is an open question
(AMB-05).
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import Field

from cii.contracts.base import ContractModel
from cii.contracts.enums import ModelCallPurpose


class ChatMessage(ContractModel):
    role: Literal["system", "user", "assistant"]
    content: str


class ChatRequest(ContractModel):
    purpose: ModelCallPurpose
    messages: list[ChatMessage]
    max_tokens: int = Field(ge=1, le=4096)
    temperature: float | None = None  # sent only if the capability flag says supported
    json_mode: bool = False  # sent as response_format only if supported
    timeout_s: float = Field(gt=0, le=120)
    query_run_id: UUID | None = None
    eval_run_id: UUID | None = None


class TokenUsage(ContractModel):
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    estimated: bool  # True when the endpoint did not report usage (ADR-0013 §6)


class ChatResponse(ContractModel):
    text: str  # sanitized: reasoning blocks removed
    finish_reason: str | None
    model_id: str
    latency_ms: int
    usage: TokenUsage  # endpoint-reported or estimated (flag)
    raw_reasoning_present: bool


__all__ = ["ChatMessage", "ChatRequest", "ChatResponse", "TokenUsage"]
