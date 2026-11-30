"""Chat model gateway contracts (F §3).

``ChatMessage``, ``ChatRequest`` and ``ChatResponse`` follow F §3 field for field.
``TokenUsage`` is referenced by F §3 but not defined there; its fields are derived from the
``model_usage_ledger`` columns (E §3.2: ``prompt_tokens``, ``completion_tokens``,
``tokens_estimated``) and ADR-0013 decision 6 (endpoint-reported usage, else an estimate flagged
as estimated). See docs/implementation/pr5-integration-persistence-foundation.md, AMB-04.

The IIT embedding contracts are defined here for application-side inference. The application obtains vectors from IIT; Qdrant stores and retrieves the supplied numeric vectors.
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator

from cii.contracts.base import ContractModel, VerbatimContractModel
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


class EmbeddingRequest(VerbatimContractModel):
    """Final-preprocessed document or query inputs for the IIT BGE embedding service.

    Verbatim: inputs are sent exactly as given. Stripping whitespace on construction would make
    the embedded text differ from the serialized input whose SHA-256 a dense unit records
    (ADR-0017 D-02: no silent modification of embedding inputs).
    """

    purpose: Literal["embedding_index", "embedding_query", "preflight"]
    inputs: list[str] = Field(min_length=1, max_length=16)
    timeout_s: float = Field(default=60.0, gt=0, le=120)

    @field_validator("inputs")
    @classmethod
    def validate_inputs(cls, values: list[str]) -> list[str]:
        if any(not value.strip() or "\x00" in value for value in values):
            raise ValueError("embedding inputs must be non-empty and contain no NUL")
        return values


class TokenUsage(ContractModel):
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    estimated: bool  # True when the endpoint did not report usage (ADR-0013 §6)


class EmbeddingResponse(ContractModel):
    """Validated vectors in exactly the same order as the request inputs."""

    vectors: list[list[float]]
    model_id: str
    dimension: int = Field(ge=1)
    latency_ms: int = Field(ge=0)
    usage: TokenUsage


class ChatResponse(ContractModel):
    text: str  # sanitized: reasoning blocks removed
    finish_reason: str | None
    model_id: str
    latency_ms: int
    usage: TokenUsage  # endpoint-reported or estimated (flag)
    raw_reasoning_present: bool


__all__ = ["ChatMessage", "ChatRequest", "ChatResponse", "EmbeddingRequest", "EmbeddingResponse", "TokenUsage"]
