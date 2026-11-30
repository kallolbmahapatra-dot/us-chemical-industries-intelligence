"""The start-up guard blocks unsafe production settings and only reports unfinished features."""

from __future__ import annotations

import pytest

from cii.config import Settings
from cii.deploy.guard import blocking, review_settings

SAFE = {
    "CII_ENVIRONMENT": "production",
    "CII_SEC_USER_AGENT_ORG": "Chemical Industries Intelligence (CII)",
    "CII_SEC_USER_AGENT_EMAIL": "ops@cii-test.dev",
    "CII_DATABASE_URL": "postgresql://cii_app:secret-DO-NOT-LEAK@db.cii-test.dev:5432/cii",
    "CII_SESSION_HMAC_KEY": "session-hmac-key-DO-NOT-LEAK-0123456789abcdef",
    "CII_OBJECT_STORE_ENDPOINT_URL": "https://projectref.supabase.co/storage/v1/s3",
    "CII_OBJECT_STORE_REGION": "ap-northeast-2",
    "CII_OBJECT_STORE_BUCKET": "cii-prod-artifacts",
    "CII_OBJECT_STORE_ACCESS_KEY_ID": "access-key-id-DO-NOT-LEAK",
    "CII_OBJECT_STORE_SECRET_ACCESS_KEY": "s3-secret-DO-NOT-LEAK-55aa",
    "CII_UI_TRUSTED_PROXY_HOPS": "1",
    "CII_API_TRUSTED_PROXY_HOPS": "1",
}


def _review(role: str = "web", **overrides: str | None):
    env = {**SAFE, **{k: v for k, v in overrides.items() if v is not None}}
    for key, value in overrides.items():
        if value is None:
            env.pop(key, None)
    return review_settings(Settings.from_env(env), env, role=role)  # type: ignore[arg-type]


def _codes(findings, severity: str) -> set[str]:
    return {f.code for f in findings if f.severity == severity}


def test_a_safe_production_configuration_has_no_blocking_finding() -> None:
    assert blocking(_review()) == []


def test_unfinished_features_are_warnings_never_errors() -> None:
    findings = _review()
    assert not blocking(findings)
    assert {"chat_not_configured", "qdrant_not_configured", "dense_units_undecided"} <= _codes(
        findings, "warning"
    )


@pytest.mark.parametrize(
    ("override", "code"),
    [
        ({"CII_SESSION_HMAC_KEY": None}, "session_key_missing"),
        ({"CII_DATABASE_URL": None}, "database_missing"),
        ({"CII_OBJECT_STORE_PROVIDER": "local", "CII_OBJECT_STORE_LOCAL_ROOT": "/data"}, "object_store_local"),
        ({"CII_OBJECT_STORE_BUCKET": None}, "object_store_incomplete"),
        ({"CII_API_INTERNAL_ROUTES_ENABLED": "true"}, "internal_routes_enabled"),
        ({"CII_LOG_LEVEL": "DEBUG"}, "log_level_debug"),
        ({"CII_API_CORS_ORIGINS": "http://app.cii-test.dev"}, "cors_plain_http_origin"),
        (
            {"CII_SEC_USER_AGENT_EMAIL": "ops@example.com", "CII_SEC_EGRESS_AUTHORIZED": "true"},
            "sec_contact_placeholder",
        ),
        ({"CII_API_TRUSTED_PROXY_HOPS": "0"}, "proxy_hops_mismatch"),
        ({"CII_API_TRUSTED_PROXY_HOPS": "2"}, "proxy_hops_mismatch"),
    ],
)
def test_unsafe_production_settings_block_start(override: dict[str, str | None], code: str) -> None:
    assert code in _codes(_review(**override), "error")


def test_the_same_problems_are_only_warnings_outside_production() -> None:
    findings = _review(CII_ENVIRONMENT="staging", CII_SESSION_HMAC_KEY=None, CII_LOG_LEVEL="DEBUG")
    assert not blocking(findings)
    assert {"session_key_missing", "log_level_debug"} <= _codes(findings, "warning")


def test_a_placeholder_contact_is_only_a_warning_while_sec_egress_is_off() -> None:
    findings = _review(CII_SEC_USER_AGENT_EMAIL="ops@example.com")
    assert "sec_contact_placeholder" in _codes(findings, "warning")
    assert not blocking(findings)


def test_an_unset_ui_hop_count_warns_that_visitors_share_one_limit() -> None:
    findings = _review(CII_UI_TRUSTED_PROXY_HOPS=None, CII_API_TRUSTED_PROXY_HOPS=None)
    assert "visitor_address_unknown" in _codes(findings, "warning")


def test_roles_apply_only_their_own_checks() -> None:
    worker = _review("worker", CII_SESSION_HMAC_KEY=None, CII_API_INTERNAL_ROUTES_ENABLED="true")
    assert not blocking(worker)  # the worker has no API surface and needs no session key


def test_reused_chat_and_embedding_credentials_are_flagged_without_revealing_them() -> None:
    shared = "shared-key-DO-NOT-LEAK-777"
    findings = _review(
        CII_IIT_API_KEY=shared,
        CII_IIT_EMBEDDING_API_KEY=shared,
        CII_IIT_CA_BUNDLE_PATH="/run/cii/a.crt",
        CII_IIT_EMBEDDING_CA_BUNDLE_PATH="/run/cii/a.crt",
    )
    assert {"chat_embedding_key_reused", "chat_embedding_ca_reused"} <= _codes(findings, "warning")
    assert all(shared not in f.message for f in findings)


def test_no_finding_message_contains_a_configured_value() -> None:
    text = " ".join(f.message for f in _review())
    for secret in ("secret-DO-NOT-LEAK", "session-hmac-key", "access-key-id", "s3-secret"):
        assert secret not in text


def test_an_unset_api_hop_count_is_not_a_mismatch_because_the_web_role_defaults_it() -> None:
    """Regression: the validator, run inside the container, does not see the entrypoint's default."""
    findings = _review(CII_API_TRUSTED_PROXY_HOPS=None)
    assert "proxy_hops_mismatch" not in {f.code for f in findings}


def test_an_unset_visitor_retention_period_is_reported_but_does_not_block() -> None:
    findings = _review()
    assert "visitor_retention_unset" in _codes(findings, "warning")
    assert blocking(findings) == []
    assert "visitor_retention_unset" not in _codes(
        _review(CII_RETENTION_VISITOR_DAYS="30"), "warning"
    )
