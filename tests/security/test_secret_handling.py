"""Secret handling across configuration and every adapter (K §4, §7; SEC-T-03/11/13/14 subset)."""

from __future__ import annotations

import os
from pathlib import Path

import httpx
import pytest

from cii.config import ConfigurationError, Settings
from cii.platform.db import DatabaseConfig, SqlAlchemyDatabase
from cii.platform.models.iit_chat import IITChatConfig, IITChatModel
from cii.platform.vectorstore.qdrant import QdrantConfig, QdrantReadOnlyClient
from tests.helpers import (
    BASE_ENV,
    DB_TEST_PASSWORD,
    IIT_TEST_KEY,
    QDRANT_TEST_KEY,
    REPO_ROOT,
    TEST_CA_BUNDLE,
)

SECRETS = (IIT_TEST_KEY, QDRANT_TEST_KEY, DB_TEST_PASSWORD)
FULL_ENV = {
    **BASE_ENV,
    "CII_IIT_API_KEY": IIT_TEST_KEY,
    "CII_IIT_CA_BUNDLE_PATH": TEST_CA_BUNDLE,
    "CII_QDRANT_URL": "https://cluster.example.test",
    "CII_QDRANT_API_KEY": QDRANT_TEST_KEY,
    "CII_DATABASE_URL": f"postgresql://cii_app:{DB_TEST_PASSWORD}@db.example.supabase.co:5432/postgres",
}


def _assert_clean(text: str) -> None:
    for secret in SECRETS:
        assert secret not in text


def test_settings_and_provider_configs_never_render_secrets() -> None:
    settings = Settings.from_env(FULL_ENV)
    _assert_clean(repr(settings))
    _assert_clean(repr(IITChatConfig.from_settings(settings)))
    _assert_clean(repr(QdrantConfig.from_settings(settings)))
    _assert_clean(repr(DatabaseConfig.from_settings(settings)))


def test_adapters_never_render_secrets() -> None:
    settings = Settings.from_env(FULL_ENV)
    transport = httpx.MockTransport(lambda _r: httpx.Response(500))
    adapters = [
        IITChatModel(IITChatConfig.from_settings(settings), transport=transport),
        QdrantReadOnlyClient(QdrantConfig.from_settings(settings), transport=transport),
        SqlAlchemyDatabase(DatabaseConfig.from_settings(settings)),
    ]
    for adapter in adapters:
        _assert_clean(repr(adapter))
        _assert_clean(str(adapter))


def test_invalid_database_url_errors_do_not_echo_credentials() -> None:
    for bad in (
        f"postgresql://cii_app:{DB_TEST_PASSWORD}@host/db?sslmode=disable",
        f"definitely not a url {DB_TEST_PASSWORD}",
    ):
        with pytest.raises(ConfigurationError) as caught:
            DatabaseConfig(url=bad)
        _assert_clean(str(caught.value))


def test_repr_of_settings_shows_non_secret_fields_for_diagnostics() -> None:
    rendered = repr(Settings.from_env(FULL_ENV))
    assert "iit_model='Qwen/Qwen3-8B'" in rendered
    assert "database_url" not in rendered


_FORBIDDEN_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".p7b", ".p7c", ".crt", ".cer", ".der"}
_SKIPPED_DIRS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".ruff_cache",
                 "node_modules"}


def test_repository_contains_no_env_files_keys_or_certificates() -> None:
    offenders: list[str] = []
    for root, dirs, files in os.walk(REPO_ROOT):
        dirs[:] = [d for d in dirs if d not in _SKIPPED_DIRS and not d.endswith(".egg-info")]
        for name in files:
            path = Path(root, name)
            lowered = name.lower()
            env_file = lowered == ".env" or (
                lowered.startswith(".env.") and lowered != ".env.example"
            )
            if env_file or path.suffix.lower() in _FORBIDDEN_SUFFIXES:
                offenders.append(str(path.relative_to(REPO_ROOT)))
    assert offenders == []


def test_env_example_contains_names_and_placeholders_only() -> None:
    example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    values = dict(
        line.split("=", 1) for line in example.splitlines()
        if line and not line.startswith("#") and "=" in line
    )
    for name in ("CII_IIT_API_KEY", "CII_QDRANT_API_KEY", "CII_QDRANT_URL", "CII_DATABASE_URL",
                 "CII_IIT_CA_BUNDLE_PATH", "CII_IIT_EMBEDDING_API_KEY",
                 "CII_IIT_EMBEDDING_CA_BUNDLE_PATH", "CII_OBJECT_STORE_ENDPOINT_URL",
                 "CII_OBJECT_STORE_ACCESS_KEY_ID", "CII_OBJECT_STORE_SECRET_ACCESS_KEY",
                 "CII_SESSION_HMAC_KEY", "CII_MIGRATION_DATABASE_URL",
                 "CII_QDRANT_WRITE_AUTHORIZED_COLLECTION",
                 "CII_OBJECT_STORE_WRITE_AUTHORIZED_BUCKET", "CII_DENSE_UNIT_TOKEN_BUDGET"):
        assert values[name] == "", f"{name} must be empty in .env.example"
