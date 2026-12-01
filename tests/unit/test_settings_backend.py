"""Settings added for the backend phase: provider separation, live-operation gates, API limits."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from cii.config import ConfigurationError, Settings
from tests.helpers import BASE_ENV, REPO_ROOT

HMAC_KEY = "session-hmac-key-DO-NOT-LEAK-0123456789abcdef"
S3_SECRET = "s3-secret-DO-NOT-LEAK-55aa"
S3_ENV = {
    **BASE_ENV,
    "CII_OBJECT_STORE_ENDPOINT_URL": "https://projectref.supabase.co/storage/v1/s3",
    "CII_OBJECT_STORE_REGION": "ap-northeast-2",
    "CII_OBJECT_STORE_BUCKET": "cii-prod-artifacts",
    "CII_OBJECT_STORE_ACCESS_KEY_ID": "access-key-id-DO-NOT-LEAK",
    "CII_OBJECT_STORE_SECRET_ACCESS_KEY": S3_SECRET,
}


def test_defaults_authorize_no_live_operation() -> None:
    settings = Settings.from_env(BASE_ENV)
    assert settings.sec_egress_authorized is False
    assert settings.object_store_writes_authorized is False
    assert settings.qdrant_write_authorized_collection is None
    assert settings.qdrant_writes_authorized_for(settings.qdrant_collection) is False
    assert settings.dense_unit_token_budget is None  # no assumed budget (ADR-0017 D-02)


def test_qdrant_writes_need_the_exact_collection_name() -> None:
    settings = Settings.from_env(
        {**BASE_ENV, "CII_QDRANT_WRITE_AUTHORIZED_COLLECTION": "cii_prod_canary_smoke_g1"}
    )
    assert settings.qdrant_writes_authorized_for("cii_prod_canary_smoke_g1") is True
    assert settings.qdrant_writes_authorized_for("cii_prod_c2_v1_e1") is False
    assert settings.qdrant_writes_authorized_for("cii_dev_v1") is False
    with pytest.raises(ConfigurationError):
        Settings.from_env({**BASE_ENV, "CII_QDRANT_WRITE_AUTHORIZED_COLLECTION": "../other"})


def test_object_store_writes_need_the_exact_bucket_name() -> None:
    assert Settings.from_env(S3_ENV).object_store_writes_authorized is False
    other = Settings.from_env(
        {**S3_ENV, "CII_OBJECT_STORE_WRITE_AUTHORIZED_BUCKET": "another-bucket"}
    )
    assert other.object_store_writes_authorized is False
    authorized = Settings.from_env(
        {**S3_ENV, "CII_OBJECT_STORE_WRITE_AUTHORIZED_BUCKET": "cii-prod-artifacts"}
    )
    assert authorized.object_store_writes_authorized is True
    assert authorized.missing_object_store_requirements() == ()


def test_object_store_requirements_are_reported_by_name() -> None:
    settings = Settings.from_env(BASE_ENV)
    assert settings.object_store_provider == "s3"
    assert settings.missing_object_store_requirements() == (
        "CII_OBJECT_STORE_ENDPOINT_URL",
        "CII_OBJECT_STORE_REGION",
        "CII_OBJECT_STORE_BUCKET",
        "CII_OBJECT_STORE_ACCESS_KEY_ID",
        "CII_OBJECT_STORE_SECRET_ACCESS_KEY",
    )
    local = Settings.from_env({**BASE_ENV, "CII_OBJECT_STORE_PROVIDER": "local"})
    assert local.missing_object_store_requirements() == ("CII_OBJECT_STORE_LOCAL_ROOT",)
    assert local.object_store_writes_authorized is False


def test_secrets_are_never_rendered() -> None:
    settings = Settings.from_env({**S3_ENV, "CII_SESSION_HMAC_KEY": HMAC_KEY})
    rendered = repr(settings) + str(settings)
    assert S3_SECRET not in rendered
    assert "access-key-id-DO-NOT-LEAK" not in rendered
    assert HMAC_KEY not in rendered
    assert settings.missing_session_requirements() == ()


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("CII_OBJECT_STORE_PROVIDER", "gcs"),
        ("CII_OBJECT_STORE_ENDPOINT_URL", "http://projectref.supabase.co/storage/v1/s3"),
        ("CII_OBJECT_STORE_BUCKET", "Bad_Bucket"),
        ("CII_OBJECT_STORE_BUCKET", "a..b"),
        ("CII_SEC_REQUESTS_PER_SECOND", "10"),  # the hard ceiling is 9
        ("CII_SEC_REQUESTS_PER_SECOND", "0"),
        ("CII_SEC_EGRESS_AUTHORIZED", "maybe"),
        ("CII_DENSE_UNIT_TOKEN_BUDGET", "512"),  # must stay below the 512-token service limit
        ("CII_DENSE_UNIT_TOKEN_BUDGET", "0"),
        ("CII_DENSE_UNIT_TOKEN_BUDGET", "many"),
        ("CII_BGE_TOKENIZER_SHA256", "not-a-hash"),
        ("CII_SESSION_HMAC_KEY", "too-short"),
        ("CII_API_CORS_ORIGINS", "*"),
        ("CII_API_CORS_ORIGINS", "https://app.example.com/path"),
        ("CII_API_MAX_REQUEST_BYTES", "10"),
        ("CII_API_REQUESTS_PER_MINUTE", "0"),
        ("CII_API_TRUSTED_PROXY_HOPS", "9"),
        ("CII_API_TRUSTED_PROXY_HOPS", "-1"),
        ("CII_IIT_CHAT_MAX_RETRIES", "6"),
        ("CII_IIT_CHAT_REQUESTS_PER_MINUTE", "61"),
        ("CII_IIT_CHAT_QUEUE_WAIT_SECONDS", "0"),
    ],
)
def test_invalid_values_are_rejected_without_echoing_them(key: str, value: str) -> None:
    with pytest.raises(ConfigurationError) as excinfo:
        Settings.from_env({**BASE_ENV, key: value})
    assert key in str(excinfo.value)
    if len(value) > 4:
        assert value not in str(excinfo.value)


def test_valid_values_are_parsed() -> None:
    settings = Settings.from_env(
        {
            **BASE_ENV,
            "CII_SEC_REQUESTS_PER_SECOND": "9",
            "CII_SEC_EGRESS_AUTHORIZED": "true",
            "CII_DENSE_UNIT_TOKEN_BUDGET": "448",
            "CII_BGE_TOKENIZER_SHA256": "a" * 64,
            "CII_API_CORS_ORIGINS": "https://app.example.com, http://localhost:8501/",
            "CII_API_TRUSTED_PROXY_HOPS": "1",
            "CII_IIT_CHAT_MAX_RETRIES": "0",
            "CII_IIT_CHAT_REQUESTS_PER_MINUTE": "30",
        }
    )
    assert settings.sec_requests_per_second == 9
    assert settings.sec_egress_authorized is True
    assert settings.dense_unit_token_budget == 448
    assert settings.api_cors_origins == ("https://app.example.com", "http://localhost:8501")
    assert settings.api_trusted_proxy_hops == 1
    assert settings.iit_chat_max_retries == 0
    assert settings.iit_chat_requests_per_minute == 30


def test_blank_values_fall_back_to_defaults() -> None:
    blank = {key: "" for key in (
        "CII_SEC_REQUESTS_PER_SECOND", "CII_SEC_EGRESS_AUTHORIZED", "CII_DENSE_UNIT_TOKEN_BUDGET",
        "CII_API_CORS_ORIGINS", "CII_API_TRUSTED_PROXY_HOPS", "CII_IIT_CHAT_MAX_RETRIES",
        "CII_OBJECT_STORE_PROVIDER", "CII_SESSION_HMAC_KEY", "CII_QDRANT_WRITE_AUTHORIZED_COLLECTION",
        "CII_OBJECT_STORE_WRITE_AUTHORIZED_BUCKET", "CII_IIT_EMBEDDING_WIRE_MODEL",
    )}
    settings = Settings.from_env({**BASE_ENV, **blank})
    assert settings == Settings.from_env(BASE_ENV)
    assert settings.iit_chat_max_retries == 3
    assert settings.api_cors_origins == ()
    assert settings.iit_embedding_wire_model == "bge-small-en-v1.5"


def test_the_example_environment_file_is_loadable_and_holds_no_secret_values() -> None:
    """`.env.example` documents every variable the settings read and assigns no credential."""
    env: dict[str, str] = {}
    for line in Path(REPO_ROOT, ".env.example").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            key, _, value = line.partition("=")
            env[key] = value
    settings = Settings.from_env(env)
    assert settings.sec_egress_authorized is False
    assert settings.object_store_writes_authorized is False
    secret_like = [key for key in env if key.endswith(("_KEY", "_SECRET_ACCESS_KEY", "_KEY_ID"))
                   or key in ("CII_DATABASE_URL", "CII_MIGRATION_DATABASE_URL")]
    assert secret_like, "expected credential variable names in the example file"
    for key in secret_like:
        assert env[key] == "", key
    documented = set(env)
    for name in (
        "CII_IIT_API_KEY", "CII_IIT_CA_BUNDLE_PATH", "CII_IIT_EMBEDDING_API_KEY",
        "CII_IIT_EMBEDDING_CA_BUNDLE_PATH", "CII_QDRANT_API_KEY", "CII_QDRANT_URL",
        "CII_QDRANT_WRITE_AUTHORIZED_COLLECTION", "CII_OBJECT_STORE_WRITE_AUTHORIZED_BUCKET",
        "CII_SEC_EGRESS_AUTHORIZED", "CII_DENSE_UNIT_TOKEN_BUDGET", "CII_SESSION_HMAC_KEY",
    ):
        assert name in documented, name


def test_the_example_environment_file_lists_every_variable_settings_reads() -> None:
    """Every ``CII_*`` name ``cii/config.py`` reads appears in ``.env.example``.

    Derived from the source, not a hand-kept list, so a new setting cannot be added without its
    example entry. (``Settings.from_env`` reads every variable by its literal name.)
    """
    source = Path(REPO_ROOT, "cii", "config.py").read_text(encoding="utf-8")
    read_by_settings = set(re.findall(r'"(CII_[A-Z0-9_]+)"', source))
    assert len(read_by_settings) > 50, "expected to find the settings' variable names"
    documented = {
        line.partition("=")[0]
        for line in Path(REPO_ROOT, ".env.example").read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    }
    assert sorted(read_by_settings - documented) == []
