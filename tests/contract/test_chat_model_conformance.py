"""ChatModel port conformance (N §2 contract layer): the IIT adapter and the fake behave alike."""

from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest

from cii.contracts.enums import ErrorCode
from cii.contracts.errors import ModelError
from cii.contracts.model_gateway import ChatResponse
from cii.platform.models.gateway import ChatModel
from cii.platform.models.iit_chat import IITChatModel
from tests.fakes.chat import FakeChatModel
from tests.helpers import chat_request, completion_payload, iit_config

RAW = "<think>hidden</think>Grounded answer."
UNAVAILABLE = ModelError(
    ErrorCode.LLM_HTTP_5XX, retryable=True, user_message="unavailable", details={}
)


def iit_ok() -> ChatModel:
    payload = completion_payload(RAW)
    return IITChatModel(iit_config(), transport=httpx.MockTransport(
        lambda _r: httpx.Response(200, json=payload)))


def iit_failing() -> ChatModel:
    return IITChatModel(iit_config(), transport=httpx.MockTransport(
        lambda _r: httpx.Response(503, text="down")))


IMPLEMENTATIONS: list[tuple[str, Callable[[], ChatModel], Callable[[], ChatModel]]] = [
    ("iit_chat", iit_ok, iit_failing),
    ("fake", lambda: FakeChatModel([RAW]), lambda: FakeChatModel([UNAVAILABLE])),
]


@pytest.fixture(params=IMPLEMENTATIONS, ids=[impl[0] for impl in IMPLEMENTATIONS])
def implementation(request: pytest.FixtureRequest):
    return request.param


def test_satisfies_the_port_and_returns_a_sanitized_response(implementation) -> None:
    _, ok, _ = implementation
    model = ok()
    assert isinstance(model, ChatModel)
    response = model.complete(chat_request())
    assert isinstance(response, ChatResponse)
    assert response.text == "Grounded answer."
    assert "<think>" not in response.text and "hidden" not in response.text
    assert response.raw_reasoning_present is True
    assert response.usage.prompt_tokens >= 0 and response.usage.completion_tokens >= 0
    assert response.latency_ms >= 0


def test_failures_surface_as_model_errors(implementation) -> None:
    _, _, failing = implementation
    with pytest.raises(ModelError) as caught:
        failing().complete(chat_request())
    assert caught.value.code is ErrorCode.LLM_HTTP_5XX
    assert caught.value.retryable is True
