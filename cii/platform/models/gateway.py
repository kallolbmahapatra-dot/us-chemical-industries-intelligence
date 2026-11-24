"""Model gateway ports (F §3). Application modules depend on these protocols, not providers."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from cii.contracts.model_gateway import (
    ChatRequest,
    ChatResponse,
    EmbeddingRequest,
    EmbeddingResponse,
)


@runtime_checkable
class ChatModel(Protocol):
    def complete(self, req: ChatRequest) -> ChatResponse: ...


@runtime_checkable
class EmbeddingModel(Protocol):
    def embed(self, request: EmbeddingRequest) -> EmbeddingResponse: ...


__all__ = ["ChatModel", "EmbeddingModel"]
