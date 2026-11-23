"""Configuration validation for the settings added in PR #5 (existing behaviour: tests/test_config.py)."""

from __future__ import annotations

import dataclasses

import pytest

from cii.config import ConfigurationError, Settings
from tests.helpers import BASE_ENV, DB_TEST_PASSWORD

DB_URL = f"postgresql://cii_app:{DB_TEST_PASSWORD}@aws-0-ap.pooler.supabase.com:5432/postgres"


def test_new_settings_have_safe_bounded_defaults() -> None:
    settings = Settings.from_env(BASE_ENV)
    assert settings.iit_connect_timeout_seconds == 10
    assert settings.qdrant_timeout_seconds == 10
    assert settings.database_url is None
    assert settings.database_ssl_root_cert == "system"
    assert settings.database_connect_timeout_seconds == 10
    assert settings.database_statement_timeout_ms == 30000
    assert settings.missing_database_requirements() == ("CII_DATABASE_URL",)


def test_database_url_is_accepted_but_never_rendered() -> None:
    settings = Settings.from_env({**BASE_ENV, "CII_DATABASE_URL": DB_URL})
    assert settings.missing_database_requirements() == ()
    assert DB_TEST_PASSWORD not in repr(settings)
    assert DB_TEST_PASSWORD not in str(settings)


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("CII_IIT_CONNECT_TIMEOUT_SECONDS", "0", "greater than zero"),
        ("CII_IIT_CONNECT_TIMEOUT_SECONDS", "61", "between 1 and 60"),
        ("CII_QDRANT_TIMEOUT_SECONDS", "abc", "must be an integer"),
        ("CII_QDRANT_TIMEOUT_SECONDS", "3600", "between 1 and 60"),
        ("CII_DATABASE_CONNECT_TIMEOUT_SECONDS", "-5", "greater than zero"),
        ("CII_DATABASE_STATEMENT_TIMEOUT_MS", "600001", "between 1 and 600000"),
    ],
)
def test_rejects_unbounded_or_invalid_values(key: str, value: str, message: str) -> None:
    with pytest.raises(ConfigurationError, match=message):
        Settings.from_env({**BASE_ENV, key: value})


def test_blank_new_settings_fall_back_to_defaults() -> None:
    # A copied .env.example with blank values must not break unrelated commands (e.g. preflight).
    settings = Settings.from_env({
        **BASE_ENV,
        "CII_IIT_CONNECT_TIMEOUT_SECONDS": "",
        "CII_QDRANT_TIMEOUT_SECONDS": " ",
        "CII_DATABASE_SSL_ROOT_CERT": "",
        "CII_DATABASE_CONNECT_TIMEOUT_SECONDS": "",
        "CII_DATABASE_STATEMENT_TIMEOUT_MS": "",
    })
    assert settings.iit_connect_timeout_seconds == 10
    assert settings.qdrant_timeout_seconds == 10
    assert settings.database_ssl_root_cert == "system"
    assert settings.database_connect_timeout_seconds == 10
    assert settings.database_statement_timeout_ms == 30000


def test_no_setting_can_disable_tls_verification() -> None:
    names = {field.name for field in dataclasses.fields(Settings)}
    assert not {name for name in names if any(
        marker in name for marker in ("verify", "insecure", "sslmode", "tls_disable")
    )}
