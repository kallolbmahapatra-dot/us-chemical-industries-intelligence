"""Bounded model calls for the LLM nodes (I §6, §7, §10).

Before every call:

* deadline: the remaining run time must exceed the call's timeout plus the margin (5 s), else
  the outcome is ``timed_out`` and no call is made (I §7);
* token budget: the estimated prompt tokens plus the call's output cap must fit the remaining
  ``max_total_tokens``, else the outcome is ``budget_exhausted`` (I §10).

Transient errors (``LLM_TIMEOUT``, ``LLM_HTTP_5XX``, ``LLM_RATE_LIMITED`` or any retryable
``CIIError``) are retried once after ``llm_retry_delay_s`` through the injected ``sleep``;
``LLM_QUOTA_EXCEEDED`` is never retried and ends the run as ``budget_exhausted`` (I §6). Other
failures return an error outcome; the node applies its own fallback. JSON mode is requested only
when ``capabilities.chat.json_mode`` is true, temperature only when supported.

The gateway strips reasoning blocks (ADR-0013); text reaching the state is the sanitized text.
Usage comes from the endpoint when reported, otherwise the gateway's estimate (flagged).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from cii.agents.models import AgentConfig
from cii.agents.runtime import RunContext
from cii.contracts.agent import CapabilityFlags
from cii.contracts.enums import ErrorCode, ModelCallPurpose
from cii.contracts.errors import CIIError
from cii.contracts.model_gateway import ChatMessage, ChatRequest
from cii.platform.clock import Clock
from cii.platform.models.gateway import ChatModel

_TRANSIENT = frozenset({ErrorCode.LLM_TIMEOUT, ErrorCode.LLM_HTTP_5XX, ErrorCode.LLM_RATE_LIMITED})


def estimate_tokens(text: str) -> int:
    """Conservative token estimate (4 characters per token, rounded up)."""
    return math.ceil(len(text) / 4)


@dataclass(frozen=True, slots=True)
class LlmOutcome:
    text: str | None
    terminal: Literal["timed_out", "budget_exhausted"] | None = None
    error_code: ErrorCode | None = None


class LlmCaller:
    def __init__(
        self,
        chat: ChatModel,
        *,
        clock: Clock,
        sleep: Callable[[float], None],
        config: AgentConfig,
        capabilities: CapabilityFlags,
    ) -> None:
        self._chat = chat
        self._clock = clock
        self._sleep = sleep
        self._config = config
        self._capabilities = capabilities

    def timeout_for(self, purpose: ModelCallPurpose) -> float:
        return float(self._config.llm_timeout_s[purpose])

    def has_time(self, run: RunContext, purpose: ModelCallPurpose) -> bool:
        needed = self.timeout_for(purpose) + self._config.llm_deadline_margin_s
        return run.remaining_s(self._clock) > needed

    def call(
        self,
        run: RunContext,
        purpose: ModelCallPurpose,
        messages: list[ChatMessage],
        *,
        json_mode: bool = False,
    ) -> LlmOutcome:
        if not self.has_time(run, purpose):
            return LlmOutcome(None, terminal="timed_out", error_code=ErrorCode.GRAPH_DEADLINE_EXCEEDED)
        max_tokens = int(self._config.max_output_tokens[purpose])
        prompt_tokens = sum(estimate_tokens(message.content) for message in messages)
        if prompt_tokens + max_tokens > run.tokens_left():
            return LlmOutcome(None, terminal="budget_exhausted", error_code=ErrorCode.TOKEN_BUDGET_EXCEEDED)
        chat = self._capabilities.chat
        request = ChatRequest(
            purpose=purpose,
            messages=messages,
            max_tokens=max_tokens,
            temperature=0.0 if chat.temperature_supported is True else None,
            json_mode=json_mode and chat.json_mode is True,
            timeout_s=min(self.timeout_for(purpose), 120.0),
            query_run_id=run.query_run_id,
            eval_run_id=run.request.eval_run_id,
        )
        last_error: ErrorCode | None = None
        for attempt in (1, 2):
            if attempt == 2:
                self._sleep(self._config.llm_retry_delay_s)
                if not self.has_time(run, purpose):
                    return LlmOutcome(
                        None, terminal="timed_out", error_code=ErrorCode.GRAPH_DEADLINE_EXCEEDED
                    )
            run.node.llm_calls += 1
            failure: CIIError | None = None
            try:
                response = self._chat.complete(request)
            except CIIError as exc:
                failure = exc
            if failure is None:
                run.model_id = response.model_id
                run.record_usage(
                    purpose,
                    response.usage.prompt_tokens,
                    response.usage.completion_tokens,
                    response.usage.estimated,
                )
                return LlmOutcome(response.text)
            last_error = failure.code
            if failure.code is ErrorCode.LLM_QUOTA_EXCEEDED:
                return LlmOutcome(None, terminal="budget_exhausted", error_code=failure.code)
            if not (failure.code in _TRANSIENT or failure.retryable):
                break
        return LlmOutcome(None, error_code=last_error)


__all__ = ["LlmCaller", "LlmOutcome", "estimate_tokens"]
