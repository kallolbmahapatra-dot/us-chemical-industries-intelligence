"""The agent's model-call budgets stay inside the IIT chat service's documented limits.

Source: "Track B inference API guide" (IIT KGP Capstone, 5 November 2026), supplied by the owner: Qwen/Qwen3-8B
allows 8,192 combined input and output tokens per call and at most 1,024 output tokens per call (512 by default).
A request above the output cap is answered with HTTP 400, so a budget above it would fail every live run.
"""

from __future__ import annotations

from cii.agents.models import DEFAULT_MAX_OUTPUT_TOKENS, AgentConfig
from cii.contracts.enums import ModelCallPurpose

IIT_MAX_OUTPUT_TOKENS_PER_CALL = 1024
IIT_MAX_COMBINED_TOKENS = 8192


def test_every_default_output_budget_is_within_the_iit_output_cap() -> None:
    assert DEFAULT_MAX_OUTPUT_TOKENS, "the agent declares its per-purpose output budgets"
    over = {purpose.value: tokens for purpose, tokens in DEFAULT_MAX_OUTPUT_TOKENS.items() if tokens > IIT_MAX_OUTPUT_TOKENS_PER_CALL}
    assert not over, over


def test_the_largest_output_budget_leaves_room_for_a_prompt_in_the_iit_context() -> None:
    largest = max(AgentConfig().max_output_tokens.values())
    assert largest <= IIT_MAX_COMBINED_TOKENS // 4, largest  # at least three quarters of the window stays for the prompt
    assert AgentConfig().max_output_tokens[ModelCallPurpose.synthesis] <= IIT_MAX_OUTPUT_TOKENS_PER_CALL
