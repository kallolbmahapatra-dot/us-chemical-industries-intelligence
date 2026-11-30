"""F §3 chat contracts and object-store result models."""

from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError

from cii.contracts.enums import ModelCallPurpose, StorageCodec
from cii.contracts.model_gateway import (
    ChatMessage,
    ChatRequest,
    ChatResponse,
    EmbeddingRequest,
    EmbeddingResponse,
    TokenUsage,
)
from cii.contracts.storage import ObjectMeta, PutResult
from tests.helpers import chat_request

KEY = "blobs/sha256/ab/" + "ab" + "0" * 62


def test_chat_request_defaults_and_types() -> None:
    request = chat_request(query_run_id=uuid4())
    assert request.purpose is ModelCallPurpose.synthesis
    assert request.temperature is None
    assert request.json_mode is False
    assert all(isinstance(message, ChatMessage) for message in request.messages)


@pytest.mark.parametrize(
    "overrides",
    [
        {"max_tokens": 0},
        {"max_tokens": 4097},
        {"timeout_s": 0},
        {"timeout_s": 120.5},
        {"purpose": "not_a_purpose"},
        {"messages": [{"role": "tool", "content": "x"}]},
        {"unexpected": True},
    ],
)
def test_chat_request_rejects_out_of_contract_values(overrides: dict) -> None:
    with pytest.raises(ValidationError):
        chat_request(**overrides)


def test_chat_request_requires_timeout() -> None:
    with pytest.raises(ValidationError):
        ChatRequest(purpose="planner", messages=[], max_tokens=1)  # type: ignore[call-arg]


def test_contract_models_are_frozen_and_strip_whitespace() -> None:
    message = ChatMessage(role="user", content="  padded  ")
    assert message.content == "padded"
    with pytest.raises(ValidationError):
        message.content = "changed"  # type: ignore[misc]


def test_token_usage_and_chat_response() -> None:
    with pytest.raises(ValidationError):
        TokenUsage(prompt_tokens=-1, completion_tokens=0, estimated=False)
    response = ChatResponse(
        text="ok",
        finish_reason=None,
        model_id="m",
        latency_ms=1,
        usage=TokenUsage(prompt_tokens=1, completion_tokens=1, estimated=True),
        raw_reasoning_present=False,
    )
    assert response.usage.estimated is True



def test_embedding_contract_matches_v093_domain_fields_and_requires_usage() -> None:
    request = EmbeddingRequest(purpose="embedding_index", inputs=["preprocessed filing text"])
    assert request.inputs == ["preprocessed filing text"]
    with pytest.raises(ValidationError):
        EmbeddingRequest(purpose="synthesis", inputs=["not an embedding purpose"])
    with pytest.raises(ValidationError):
        EmbeddingRequest(purpose="embedding_query", inputs=["   "])

    response = EmbeddingResponse(
        vectors=[[0.1, 0.2]],
        model_id="BAAI/bge-small-en-v1.5",
        dimension=2,
        latency_ms=1,
        usage=TokenUsage(prompt_tokens=4, completion_tokens=0, estimated=True),
    )
    assert response.dimension == 2
    assert response.usage.estimated is True
    with pytest.raises(ValidationError):
        EmbeddingResponse(
            vectors=[[0.1, 0.2]],
            model_id="BAAI/bge-small-en-v1.5",
            dimension=2,
            latency_ms=1,
        )


def test_put_result_and_object_meta_validate_keys() -> None:
    result = PutResult(key=KEY, existed=False, stored_byte_size=3, codec=StorageCodec.identity)
    assert result.codec is StorageCodec.identity
    ObjectMeta(key=KEY, stored_byte_size=0, content_type=None)
    with pytest.raises(ValidationError):
        PutResult(key="raw/0000029915/file.htm", existed=False, stored_byte_size=1, codec="gzip")
    with pytest.raises(ValidationError):
        ObjectMeta(key=KEY, stored_byte_size=-1, content_type="text/html")


def test_embedding_inputs_are_kept_verbatim() -> None:
    """The text sent must be byte-identical to the text whose hash a dense unit records."""
    from cii.contracts.model_gateway import EmbeddingRequest

    request = EmbeddingRequest(purpose="embedding_index", inputs=["  leading and trailing  \n"])
    assert request.inputs == ["  leading and trailing  \n"]
