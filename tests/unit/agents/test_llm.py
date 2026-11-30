"""Bounded model calls: deadline, token budget, retries (I §6, §7, §10)."""

from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

from cii.agents.llm import LlmCaller, estimate_tokens
from cii.agents.models import AgentConfig
from cii.agents.runtime import ProgressEmitter, RunContext
from cii.contracts.agent import CapabilityFlags, ChatCapabilityFlags, ResearchRequest, TokenBudget
from cii.contracts.enums import ErrorCode, ModelCallPurpose
from cii.contracts.model_gateway import ChatMessage
from cii.platform.clock import FixedClock
from tests.fakes.agents import T0, model_error
from tests.fakes.chat import FakeChatModel

MESSAGES = [ChatMessage(role="user", content="hello")]


def setup(script: list[object], *, budget: int = 10_000, deadline_s: float = 90.0) -> tuple[LlmCaller, RunContext, FakeChatModel, list[float]]:
    clock = FixedClock(T0)
    chat = FakeChatModel(script)  # type: ignore[arg-type]
    sleeps: list[float] = []
    caller = LlmCaller(
        chat, clock=clock, sleep=sleeps.append, config=AgentConfig(),
        capabilities=CapabilityFlags(chat=ChatCapabilityFlags(json_mode=True, max_context_tokens=4096)),
    )
    req = ResearchRequest(session_id=None, origin="ui", text="q", issuer_ids=[])
    run = RunContext(
        query_run_id=uuid4(), request=req, started_at=T0, deadline=T0 + timedelta(seconds=deadline_s),
        progress=ProgressEmitter(None, clock, T0), budget=TokenBudget(max_total_tokens=budget),
    )
    return caller, run, chat, sleeps


def test_success_records_usage_and_call_count() -> None:
    caller, run, chat, _ = setup(["answer"])
    outcome = caller.call(run, ModelCallPurpose.planner, MESSAGES, json_mode=True)
    assert outcome.text == "answer" and run.node.llm_calls == 1
    assert run.token_usage["planner"]["calls"] == 1 and run.budget.estimated
    assert chat.requests[0].json_mode is True and chat.requests[0].max_tokens == 400


def test_transient_error_is_retried_once_after_two_seconds() -> None:
    caller, run, chat, sleeps = setup([model_error(ErrorCode.LLM_RATE_LIMITED, retryable=True), "ok"])
    assert caller.call(run, ModelCallPurpose.synthesis, MESSAGES).text == "ok"
    assert sleeps == [2.0] and len(chat.requests) == 2 and run.node.llm_calls == 2


def test_second_transient_failure_returns_the_error_for_the_node_fallback() -> None:
    caller, run, _, sleeps = setup([model_error(ErrorCode.LLM_HTTP_5XX, retryable=True)] * 2)
    outcome = caller.call(run, ModelCallPurpose.planner, MESSAGES)
    assert outcome.text is None and outcome.error_code is ErrorCode.LLM_HTTP_5XX and sleeps == [2.0]


def test_non_retryable_errors_are_not_retried() -> None:
    caller, run, chat, sleeps = setup([model_error(ErrorCode.LLM_HTTP_4XX, retryable=False)])
    assert caller.call(run, ModelCallPurpose.planner, MESSAGES).error_code is ErrorCode.LLM_HTTP_4XX
    assert sleeps == [] and len(chat.requests) == 1


def test_quota_exhaustion_is_terminal_and_never_retried() -> None:
    caller, run, chat, _ = setup([model_error(ErrorCode.LLM_QUOTA_EXCEEDED, retryable=False)])
    outcome = caller.call(run, ModelCallPurpose.synthesis, MESSAGES)
    assert outcome.terminal == "budget_exhausted" and len(chat.requests) == 1


def test_no_call_without_time_for_the_timeout_plus_margin() -> None:
    caller, run, chat, _ = setup(["x"], deadline_s=50.0)
    assert caller.call(run, ModelCallPurpose.synthesis, MESSAGES).terminal == "timed_out"
    assert caller.call(run, ModelCallPurpose.planner, MESSAGES).text == "x"
    assert len(chat.requests) == 1


def test_no_call_when_the_token_budget_cannot_hold_it() -> None:
    caller, run, chat, _ = setup(["x"], budget=500)
    assert caller.call(run, ModelCallPurpose.synthesis, MESSAGES).terminal == "budget_exhausted"
    assert chat.requests == []


def test_the_prompt_token_estimate_counts_each_digit_and_symbol() -> None:
    """Live acceptance 2026-11-30 (A01): filing tables are digit-heavy and the served model's tokenizer
    splits numbers into digits; ``ceil(chars / 4)`` undercounted them and the request overflowed."""
    assert estimate_tokens("") == 0
    assert estimate_tokens("abcd efgh") == 3  # 9 plain characters -> ceil(9 / 4)
    row = "| Global Water | 5,123.4 | 4,987.1 |"
    digits_and_symbols = sum(1 for ch in row if ch.isdigit() or not (ch.isalnum() or ch.isspace() or ch == "_"))
    assert digits_and_symbols == 18  # 10 digits, 4 bars, 2 commas, 2 points
    assert estimate_tokens(row) == digits_and_symbols + -(-(len(row) - digits_and_symbols) // 4)
    assert estimate_tokens(row) > -(-len(row) // 4)  # more conservative than chars / 4 for tables
    prose = "The company sells water treatment programs to industrial customers in many markets"
    assert estimate_tokens(prose) == -(-len(prose) // 4)  # plain prose is unchanged
