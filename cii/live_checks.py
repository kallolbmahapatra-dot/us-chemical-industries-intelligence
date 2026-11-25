"""Owner-run, read-only live checks for the PR #5 provider adapters.

This module is for the project owner's own machine. It is never run by CI or unit tests, and it
must never be run with credentials pasted into chat, issues or pull requests. Configuration comes
from process environment variables (names in ``.env.example``).

Usage (any shell)::

    python -m cii.live_checks iit-models            # GET /models (read-only)
    python -m cii.live_checks qdrant                # GET / and GET /collections/{name} (read-only)
    python -m cii.live_checks postgres              # read-only health transaction, rolled back
    python -m cii.live_checks all                   # the three checks above
    python -m cii.live_checks iit-chat --allow-iit-quota   # ONE short chat completion (uses quota)
    python -m cii.live_checks iit-embeddings --allow-iit-embedding-quota  # one synthetic embedding

The report is JSON with statuses, versions, booleans, counts and error codes only. It never
contains API keys, connection strings, request headers, prompts or response bodies.
Exit codes: 0 all requested checks passed; 1 a check failed or was skipped; 2 configuration error.

Unlike ``cii.preflight`` (PR #4), which uses its own urllib requests, these checks exercise the
adapters that the application uses (``IITChatModel``, ``QdrantReadOnlyClient``,
``SqlAlchemyDatabase``).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from typing import Any

from cii.config import ConfigurationError, Settings
from cii.contracts.errors import CIIError
from cii.contracts.model_gateway import ChatRequest, EmbeddingRequest
from cii.platform.db import DatabaseConfig, SqlAlchemyDatabase
from cii.platform.models.iit_chat import IITChatConfig, IITChatModel
from cii.platform.models.iit_embeddings import IITEmbeddingConfig, IITEmbeddingModel
from cii.platform.vectorstore.qdrant import QdrantConfig, QdrantReadOnlyClient

# Module-level factories so unit tests can substitute fakes; production code never changes them.
iit_model_factory: Callable[[IITChatConfig], Any] = IITChatModel
iit_embedding_factory: Callable[[IITEmbeddingConfig], Any] = IITEmbeddingModel
qdrant_client_factory: Callable[[QdrantConfig], Any] = QdrantReadOnlyClient
database_factory: Callable[[DatabaseConfig], Any] = SqlAlchemyDatabase

READ_ONLY_CHECKS = ("iit-models", "qdrant", "postgres")  # embedding POST is opt-in, not read-only
_CANARY_REQUEST = {
    "purpose": "preflight",
    "messages": [
        {"role": "system", "content": "Reply with the single word OK."},
        {"role": "user", "content": "Connectivity check."},
    ],
    "max_tokens": 16,
    "timeout_s": 60,
}


def _result(check: str, status: str, **details: Any) -> dict[str, Any]:
    return {"check": check, "status": status, "details": details}


def _failure(check: str, error: CIIError) -> dict[str, Any]:
    return _result(
        check,
        "fail",
        code=error.code.value,
        retryable=error.retryable,
        failure=error.details.get("failure"),
        message=error.user_message,
    )


def check_iit_models(settings: Settings) -> dict[str, Any]:
    config = IITChatConfig.from_settings(settings)
    with iit_model_factory(config) as model:
        listed = model.available_models()
    ok = config.model in listed
    return _result(
        "iit-models",
        "pass" if ok else "fail",
        configured_model=config.model,
        configured_model_listed=ok,
        models_listed=len(listed),
    )


def check_iit_chat(settings: Settings) -> dict[str, Any]:
    config = IITChatConfig.from_settings(settings)
    with iit_model_factory(config) as model:
        response = model.complete(ChatRequest.model_validate(_CANARY_REQUEST))
    return _result(
        "iit-chat",
        "pass",
        model_id_matches_config=response.model_id == config.model,
        finish_reason=response.finish_reason,
        text_length=len(response.text),
        usage_reported=not response.usage.estimated,
        raw_reasoning_present=response.raw_reasoning_present,
        latency_ms=response.latency_ms,
    )


def check_iit_embeddings(settings: Settings) -> dict[str, Any]:
    """Send one synthetic embedding request; opt-in because it contacts IIT and may use quota."""
    config = IITEmbeddingConfig.from_settings(settings)
    request = EmbeddingRequest(
        purpose="preflight",
        inputs=["CII synthetic embedding connectivity probe; no customer or filing data."],
        timeout_s=settings.iit_embedding_timeout_seconds,
    )
    with iit_embedding_factory(config) as model:
        response = model.embed(request)
    return _result(
        "iit-embeddings",
        "pass",
        model_id_matches_config=response.model_id == config.model,
        dimensions=response.dimension,
        vector_count=len(response.vectors),
        usage_estimated=response.usage.estimated,
        vector_values_not_returned=True,
        latency_ms=response.latency_ms,
    )


def check_qdrant(settings: Settings) -> dict[str, Any]:
    config = QdrantConfig.from_settings(settings)
    with qdrant_client_factory(config) as client:
        inspection = client.inspect()
    return _result(
        "qdrant",
        "pass" if inspection.ok else "fail",
        collection=inspection.collection,
        server_version=inspection.server_version,
        server_version_supported=inspection.server_version_supported,
        failures=list(inspection.failures),
        warnings=list(inspection.warnings),
        note="Conformance with spec v1.0.1 only; not an M6 readiness check (AMB-08).",
    )


def check_postgres(settings: Settings) -> dict[str, Any]:
    config = DatabaseConfig.from_settings(settings)
    database = database_factory(config)
    try:
        health = database.health_check()
    finally:
        database.dispose()
    return _result(
        "postgres",
        "pass" if health.ok else "fail",
        server_version=health.server_version,
        server_version_supported=health.version_supported,
        tls_in_use=health.tls_in_use,
        read_only_transaction=health.read_only_transaction,
        statement_timeout_ms=health.statement_timeout_ms,
        statement_timeout_applied=health.statement_timeout_applied,
        latency_ms=health.latency_ms,
    )


CHECKS: dict[str, Callable[[Settings], dict[str, Any]]] = {
    "iit-models": check_iit_models,
    "iit-chat": check_iit_chat,
    "iit-embeddings": check_iit_embeddings,
    "qdrant": check_qdrant,
    "postgres": check_postgres,
}


def run_check(name: str, settings: Settings) -> dict[str, Any]:
    try:
        return CHECKS[name](settings)
    except ConfigurationError as exc:  # messages name variables, never values
        return _result(name, "skipped", reason=str(exc))
    except CIIError as exc:
        return _failure(name, exc)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m cii.live_checks",
        description="Owner-run, read-only live checks of the CII provider adapters.",
    )
    parser.add_argument("check", choices=[*READ_ONLY_CHECKS, "iit-chat", "iit-embeddings", "all"])
    parser.add_argument(
        "--allow-iit-embedding-quota",
        action="store_true",
        help="required for iit-embeddings, which sends one synthetic embedding request",
    )
    parser.add_argument(
        "--allow-iit-quota",
        action="store_true",
        help="required for iit-chat, which sends one short chat completion and uses IIT quota",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.check == "iit-embeddings" and not args.allow_iit_embedding_quota:
        print(json.dumps({"error": "iit-embeddings contacts IIT and may use quota; rerun with --allow-iit-embedding-quota"}))
        return 2
    if args.check == "iit-chat" and not args.allow_iit_quota:
        print(json.dumps({"error": "iit-chat uses IIT quota; rerun with --allow-iit-quota"}))
        return 2
    try:
        settings = Settings.from_env()
    except ConfigurationError as exc:
        print(json.dumps({"error": str(exc)}))
        return 2
    names = READ_ONLY_CHECKS if args.check == "all" else (args.check,)
    results = [run_check(name, settings) for name in names]
    print(json.dumps({"checks": results}, indent=2))
    return 0 if all(result["status"] == "pass" for result in results) else 1


if __name__ == "__main__":
    sys.exit(main())
