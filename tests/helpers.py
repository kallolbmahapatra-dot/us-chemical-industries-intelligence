"""Shared builders for unit tests. No network, no real credentials."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import certifi

from cii.contracts.model_gateway import ChatRequest
from cii.platform.models.iit_chat import ChatCapabilities, IITChatConfig

REPO_ROOT = Path(__file__).resolve().parents[1]
ARCHITECTURE = REPO_ROOT / "architecture-design" / "v0.9.3"
QDRANT_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "qdrant"

# Obviously fake values used to prove that secrets never leak.
IIT_TEST_KEY = "iit-test-key-DO-NOT-LEAK-7f3a"
IIT_EMBEDDING_TEST_KEY = "iit-embedding-test-key-DO-NOT-LEAK-2c9e"
QDRANT_TEST_KEY = "qdrant-test-key-DO-NOT-LEAK-91bc"
DB_TEST_PASSWORD = "db-test-password-DO-NOT-LEAK-c0de"

BASE_ENV = {
    "CII_SEC_USER_AGENT_ORG": "Chemical Industries Intelligence (CII)",
    "CII_SEC_USER_AGENT_EMAIL": "cii-test@example.com",
}

# A real PEM bundle shipped with certifi (a hard dependency of httpx). Used only as a loadable
# "CA bundle" file so no certificate has to be generated or committed.
TEST_CA_BUNDLE = certifi.where()


def load_qdrant_fixture(name: str) -> dict[str, Any]:
    with (QDRANT_FIXTURES / name).open(encoding="utf-8") as handle:
        return copy.deepcopy(json.load(handle))


def valid_collection_result() -> dict[str, Any]:
    return load_qdrant_fixture("synthetic_collection_cii_dev_v1_rest.json")["result"]


def iit_config(**overrides: Any) -> IITChatConfig:
    values: dict[str, Any] = {
        "base_url": "https://iit.example.test/v1",
        "model": "Qwen/Qwen3-8B",
        "api_key": IIT_TEST_KEY,
        "ca_bundle_path": TEST_CA_BUNDLE,
        "connect_timeout_s": 5.0,
        "capabilities": ChatCapabilities(),
    }
    values.update(overrides)
    return IITChatConfig(**values)


def chat_request(**overrides: Any) -> ChatRequest:
    values: dict[str, Any] = {
        "purpose": "synthesis",
        "messages": [
            {"role": "system", "content": "You answer from evidence only."},
            {"role": "user", "content": "Summarize the risk factors."},
        ],
        "max_tokens": 64,
        "timeout_s": 30,
    }
    values.update(overrides)
    return ChatRequest(**values)


def completion_payload(
    content: Any = "Answer.",
    *,
    model: Any = "Qwen/Qwen3-8B",
    finish_reason: Any = "stop",
    usage: Any = None,
    extra_message: dict[str, Any] | None = None,
) -> dict[str, Any]:
    message: dict[str, Any] = {"role": "assistant", "content": content, **(extra_message or {})}
    payload: dict[str, Any] = {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "created": 0,
        "model": model,
        "choices": [{"index": 0, "message": message, "finish_reason": finish_reason}],
    }
    if usage is not None:
        payload["usage"] = usage
    return payload
