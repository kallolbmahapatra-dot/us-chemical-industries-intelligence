"""``FakeChatModel``: deterministic ``ChatModel`` for unit tests (N §1)."""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Iterable

from cii.contracts.errors import ModelError
from cii.contracts.model_gateway import ChatRequest, ChatResponse, TokenUsage
from cii.platform.models.sanitize import strip_reasoning


class FakeChatModel:
    """Returns scripted texts (sanitized like the real adapter) or raises scripted errors."""

    def __init__(
        self, script: Iterable[str | ModelError] = (), *, model_id: str = "fake-chat-model"
    ) -> None:
        self._script: deque[str | ModelError] = deque(script)
        self.model_id = model_id
        self.requests: list[ChatRequest] = []

    def complete(self, req: ChatRequest) -> ChatResponse:
        self.requests.append(req)
        item = self._script.popleft() if self._script else "OK"
        if isinstance(item, ModelError):
            raise item
        text, reasoning = strip_reasoning(item)
        prompt_chars = sum(len(message.content) for message in req.messages)
        return ChatResponse(
            text=text,
            finish_reason="stop",
            model_id=self.model_id,
            latency_ms=0,
            usage=TokenUsage(
                prompt_tokens=math.ceil(prompt_chars / 4),
                completion_tokens=math.ceil(len(item) / 4),
                estimated=True,
            ),
            raw_reasoning_present=reasoning,
        )
