"""The owner-run live-check CLI, exercised entirely with fakes (no network, guard in conftest)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from cii import live_checks
from cii.contracts.enums import ErrorCode
from cii.contracts.errors import IndexingError, StorageError
from cii.platform.vectorstore.qdrant import inspect_collection
from tests.fakes.chat import FakeChatModel
from tests.fakes.database import FakeDatabase
from tests.fakes.embeddings import FakeEmbeddingModel
from tests.fakes.vectorstore import FakeVectorStoreInspector
from tests.helpers import (
    BASE_ENV,
    DB_TEST_PASSWORD,
    IIT_EMBEDDING_TEST_KEY,
    IIT_TEST_KEY,
    QDRANT_TEST_KEY,
    TEST_CA_BUNDLE,
    valid_collection_result,
)

FULL_ENV = {
    **BASE_ENV,
    "CII_IIT_API_KEY": IIT_TEST_KEY,
    "CII_IIT_CA_BUNDLE_PATH": TEST_CA_BUNDLE,
    "CII_IIT_EMBEDDING_API_KEY": IIT_EMBEDDING_TEST_KEY,
    "CII_IIT_EMBEDDING_CA_BUNDLE_PATH": TEST_CA_BUNDLE,
    "CII_QDRANT_URL": "https://cluster.example.test",
    "CII_QDRANT_API_KEY": QDRANT_TEST_KEY,
    "CII_DATABASE_URL": (
        f"postgresql://cii_app:{DB_TEST_PASSWORD}@db.example.supabase.co:5432/postgres"
    ),
}


class _ContextFake:
    """Adds the context-manager protocol the real adapters provide."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner

    def __enter__(self) -> Any:
        return self.inner

    def __exit__(self, *_exc: object) -> None:
        return None


class _ListingChat(FakeChatModel):
    def __init__(self, models: tuple[str, ...], **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._models = models

    def available_models(self) -> tuple[str, ...]:
        return self._models


class _Inspectable:
    def __init__(self, inspector: FakeVectorStoreInspector, collection: str) -> None:
        self._inspector, self._collection = inspector, collection

    def inspect(self):
        return inspect_collection(self._inspector, self._collection)


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in FULL_ENV.items():
        monkeypatch.setenv(key, value)


@pytest.fixture
def fakes(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    state: dict[str, Any] = {
        "chat": _ListingChat(("Qwen/Qwen3-8B",), script=["OK"], model_id="Qwen/Qwen3-8B"),
        "inspector": FakeVectorStoreInspector(collections={"cii_dev_v1": valid_collection_result()}),
        "database": FakeDatabase(),
        "embedding": FakeEmbeddingModel(),
        "embedding_configs": [],
    }

    def embedding_factory(config: Any) -> Any:
        state["embedding_configs"].append(config)
        return _ContextFake(state["embedding"])

    monkeypatch.setattr(live_checks, "iit_embedding_factory", embedding_factory)
    monkeypatch.setattr(live_checks, "iit_model_factory", lambda _c: _ContextFake(state["chat"]))
    monkeypatch.setattr(
        live_checks,
        "qdrant_client_factory",
        lambda c: _ContextFake(_Inspectable(state["inspector"], c.collection)),
    )
    monkeypatch.setattr(live_checks, "database_factory", lambda _c: state["database"])
    return state


def _run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, dict[str, Any], str]:
    code = live_checks.main(list(argv))
    out = capsys.readouterr().out
    return code, json.loads(out), out


def test_all_runs_the_three_read_only_checks_and_never_the_chat_call(env, fakes, capsys) -> None:
    code, report, out = _run(capsys, "all")
    assert code == 0
    assert [c["check"] for c in report["checks"]] == ["iit-models", "qdrant", "postgres"]
    assert all(c["status"] == "pass" for c in report["checks"])
    assert fakes["chat"].requests == []  # no completion was sent
    assert fakes["database"].disposed is True
    for secret in (IIT_TEST_KEY, QDRANT_TEST_KEY, DB_TEST_PASSWORD):
        assert secret not in out


def test_iit_chat_requires_explicit_quota_consent(env, fakes, capsys, monkeypatch) -> None:
    monkeypatch.setattr(live_checks, "iit_model_factory", lambda _c: pytest.fail("constructed"))
    code = live_checks.main(["iit-chat"])
    assert code == 2
    assert "--allow-iit-quota" in capsys.readouterr().out


def test_iit_chat_reports_shape_facts_not_content(env, fakes, capsys) -> None:
    code, report, out = _run(capsys, "iit-chat", "--allow-iit-quota")
    details = report["checks"][0]["details"]
    assert code == 0
    assert details["model_id_matches_config"] is True
    assert details["text_length"] == 2
    assert "OK" not in out  # the response text itself is never printed
    assert len(fakes["chat"].requests) == 1
    assert fakes["chat"].requests[0].max_tokens == 16


def test_failures_report_codes_and_exit_nonzero(env, fakes, capsys) -> None:
    fakes["database"] = FakeDatabase(error=StorageError(
        ErrorCode.STORE_READ_FAILED, retryable=False, user_message="rejected",
        details={"component": "postgres", "failure": "authentication", "sqlstate": "28P01"}))
    code, report, _ = _run(capsys, "postgres")
    assert code == 1
    assert report["checks"][0]["status"] == "fail"
    assert report["checks"][0]["details"]["failure"] == "authentication"


def test_missing_collection_and_unlisted_model_fail(env, fakes, capsys) -> None:
    fakes["inspector"] = FakeVectorStoreInspector(collections={})
    code, report, _ = _run(capsys, "qdrant")
    assert code == 1 and report["checks"][0]["details"]["code"] == "INDEX_NOT_READY"
    fakes["chat"] = _ListingChat(("other/model",))
    code, report, _ = _run(capsys, "iit-models")
    assert code == 1 and report["checks"][0]["details"]["configured_model_listed"] is False


def test_unconfigured_provider_is_skipped_with_variable_names_only(fakes, capsys, monkeypatch):
    for key, value in BASE_ENV.items():
        monkeypatch.setenv(key, value)
    for key in ("CII_DATABASE_URL", "CII_QDRANT_URL", "CII_QDRANT_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    code, report, _ = _run(capsys, "postgres")
    assert code == 1
    assert report["checks"][0] == {
        "check": "postgres", "status": "skipped",
        "details": {"reason": "Database is not configured; missing: CII_DATABASE_URL"},
    }


def test_invalid_settings_exit_with_configuration_error(monkeypatch, capsys) -> None:
    monkeypatch.delenv("CII_SEC_USER_AGENT_ORG", raising=False)
    assert live_checks.main(["qdrant"]) == 2
    assert "CII_SEC_USER_AGENT_ORG" in capsys.readouterr().out


def test_index_errors_are_reported_not_raised(env, fakes, capsys, monkeypatch) -> None:
    def broken(_c):
        raise IndexingError(ErrorCode.QDRANT_UNAVAILABLE, retryable=True, user_message="down",
                            details={"failure": "connection"})

    monkeypatch.setattr(live_checks, "qdrant_client_factory", broken)
    code, report, _ = _run(capsys, "qdrant")
    assert code == 1
    assert report["checks"][0]["details"]["retryable"] is True


def test_iit_embeddings_requires_explicit_quota_consent(env, fakes, capsys) -> None:
    code, payload, _out = _run(capsys, "iit-embeddings")
    assert code == 2
    assert "--allow-iit-embedding-quota" in payload["error"]
    assert fakes["embedding"].requests == []


def test_iit_embeddings_sends_one_synthetic_input_with_the_embedding_credentials(
    env, fakes, capsys
) -> None:
    """Regression: the check used the pre-remediation field names and crashed before any call."""
    code, payload, out = _run(capsys, "iit-embeddings", "--allow-iit-embedding-quota")
    assert code == 0, out
    details = payload["checks"][0]["details"]
    assert payload["checks"][0]["status"] == "pass"
    assert details["dimensions"] == 384
    assert details["vector_count"] == 1
    assert details["model_id_matches_config"] is True
    assert details["vector_values_not_returned"] is True
    sent = fakes["embedding"].requests
    assert len(sent) == 1 and len(sent[0].inputs) == 1 and sent[0].purpose == "preflight"
    config = fakes["embedding_configs"][0]
    assert config.api_key == IIT_EMBEDDING_TEST_KEY  # never the chat key
    assert IIT_EMBEDDING_TEST_KEY not in out and IIT_TEST_KEY not in out


def test_iit_embeddings_is_skipped_when_only_the_chat_service_is_configured(
    fakes, capsys, monkeypatch
) -> None:
    for key, value in FULL_ENV.items():
        if "EMBEDDING" not in key:
            monkeypatch.setenv(key, value)
    code, payload, out = _run(capsys, "iit-embeddings", "--allow-iit-embedding-quota")
    assert code == 1
    assert payload["checks"][0]["status"] == "skipped"
    assert "CII_IIT_EMBEDDING_API_KEY" in payload["checks"][0]["details"]["reason"]
    assert IIT_TEST_KEY not in out
    assert fakes["embedding"].requests == []
