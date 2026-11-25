from __future__ import annotations

import pytest

from app.config import UiConfigError, load_settings, validate_base_url


def test_defaults_are_mock_mode_on_loopback():
    s = load_settings({})
    assert s.is_mock and s.api_base_url == "http://127.0.0.1:8000" and s.api_timeout_seconds == 20.0 and s.ca_bundle_path is None


def test_live_mode_reads_base_url_and_timeout():
    s = load_settings({"CII_UI_API_MODE": "live", "CII_API_BASE_URL": "https://api.cii.example.org", "CII_UI_API_TIMEOUT_S": "45", "CII_UI_CA_BUNDLE_PATH": "/etc/ca.pem"})
    assert not s.is_mock and s.api_base_url == "https://api.cii.example.org" and s.api_timeout_seconds == 45 and s.ca_bundle_path == "/etc/ca.pem"


@pytest.mark.parametrize("url", ["http://localhost:8000", "http://127.0.0.1:9000", "https://api.example.com", "http://[::1]:8000"])
def test_valid_base_urls(url):
    assert validate_base_url(url)


@pytest.mark.parametrize(
    "url",
    ["http://api.example.com", "ftp://x", "https://user:pw@api.example.com", "https://api.example.com/v1", "https://api.example.com?x=1", "api.example.com", "https://"],
)
def test_invalid_base_urls(url):
    with pytest.raises(UiConfigError):
        validate_base_url(url)


def test_credentials_in_url_are_not_echoed():
    with pytest.raises(UiConfigError) as info:
        validate_base_url("https://admin:hunter2@api.example.com")
    assert "hunter2" not in str(info.value) and "admin" not in str(info.value)


@pytest.mark.parametrize(("key", "value"), [("CII_UI_API_MODE", "demo"), ("CII_UI_API_TIMEOUT_S", "abc"), ("CII_UI_API_TIMEOUT_S", "0"), ("CII_UI_API_TIMEOUT_S", "500")])
def test_invalid_values_are_rejected(key, value):
    with pytest.raises(UiConfigError):
        load_settings({key: value})


def test_production_refuses_the_synthetic_backend():
    with pytest.raises(UiConfigError, match="not allowed"):
        load_settings({"CII_ENVIRONMENT": "production"})
    assert load_settings({"CII_ENVIRONMENT": "production", "CII_UI_API_MODE": "live", "CII_API_BASE_URL": "https://api.example.com"}).environment == "production"


def test_ui_reads_no_provider_credentials():
    import inspect

    import app.config as cfg

    source = inspect.getsource(cfg)
    for name in ("CII_IIT_API_KEY", "CII_QDRANT_API_KEY", "CII_DATABASE_URL", "CII_IIT_EMBEDDING_API_KEY"):
        assert name not in source.replace('"""', "").split("def load_settings")[1]
