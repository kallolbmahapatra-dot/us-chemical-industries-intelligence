"""Chat model port (F §3). Every module calls a chat model only through this protocol."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from cii.contracts.model_gateway import ChatRequest, ChatResponse


@runtime_checkable
class ChatModel(Protocol):
    def complete(self, req: ChatRequest) -> ChatResponse: ...


__all__ = ["ChatModel"]
