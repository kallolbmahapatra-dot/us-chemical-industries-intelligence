"""Provider URL and collection-name validation (review findings F-04..F-14)."""

from __future__ import annotations

from typing import Any

import pytest

from cii.config import (
    ConfigurationError,
    Settings,
    validate_collection_name,
    validate_https_base_url,
)
from tests.fakes.qdrant_http import qdrant_config
from tests.helpers import BASE_ENV, DB_TEST_PASSWORD, iit_config

GOOD_URLS = [
    "https://cluster.example.test:6333",
    "https://iit.example.test/v1",
    "https://iit.example.test:8443/v1/openai",
    "https://[2001:db8::1]:443/v1",
    "HTTPS://Cluster.Example.Test",
]

SECRET = DB_TEST_PASSWORD  # stands in for a credential that must never be echoed

BAD_URLS = [
    # not https / no host
    ("http://host.example.test", "absolute HTTPS URL"),
    ("ftp://host.example.test", "absolute HTTPS URL"),
    ("host.example.test", "absolute HTTPS URL"),
    ("https://", "absolute HTTPS URL"),
    ("https:///v1", "absolute HTTPS URL"),
    ("https://:443/v1", "absolute HTTPS URL"),
    # an unusable port
    ("https://host.example.test:99999", "absolute HTTPS URL"),
    ("https://host.example.test:abc", "absolute HTTPS URL"),
    # user information: sent as Basic credentials and echoed by repr/logs
    (f"https://user:{SECRET}@host.example.test", "user information"),
    (f"https://{SECRET}@host.example.test/v1", "user information"),
    ("https://@host.example.test", "user information"),
    ("https://:@host.example.test", "user information"),
    (f"https://host.example.test@evil.example.test:{SECRET}@x/", "user information"),
    # query and fragment
    (f"https://host.example.test/v1?api_key={SECRET}", "query string"),
    ("https://host.example.test?", "query string"),
    ("https://host.example.test/v1?", "query string"),
    (f"https://host.example.test/v1#{SECRET}", "fragment"),
    ("https://host.example.test#", "fragment"),
    # characters parsers disagree about
    ("https://host.example.test/v1 ", "absolute HTTPS URL"),
    ("https://host .example.test", "absolute HTTPS URL"),
    ("https://host.example.test/v1\n", "absolute HTTPS URL"),
    ("https://host.example.test\\@evil.example.test", "absolute HTTPS URL"),
    ("https://host.example.test/v1\x00", "absolute HTTPS URL"),
]


@pytest.mark.parametrize("url", GOOD_URLS)
def test_plain_https_base_urls_are_accepted(url: str) -> None:
    assert validate_https_base_url(url, "X") == url
    iit_config(base_url=url)
    qdrant_config(url=url)


@pytest.mark.parametrize(("url", "message"), BAD_URLS)
def test_unsafe_base_urls_are_rejected_everywhere_without_echoing_them(
    url: str, message: str
) -> None:
    with pytest.raises(ConfigurationError, match=message) as caught:
        validate_https_base_url(url, "THE_LABEL")
    assert "THE_LABEL" in str(caught.value)
    for build in (lambda: iit_config(base_url=url), lambda: qdrant_config(url=url)):
        with pytest.raises(ConfigurationError, match=message) as caught:
            build()
        assert SECRET not in str(caught.value) and url not in str(caught.value)
    if url != url.strip():
        return  # Settings trims whitespace around an environment value (a trailing newline is
        #         common and harmless); the config classes above still refuse it.
    for key in ("CII_IIT_BASE_URL", "CII_QDRANT_URL"):
        env: dict[str, Any] = {**BASE_ENV, "CII_QDRANT_API_KEY": "k", key: url}
        with pytest.raises(ConfigurationError, match=message) as caught:
            Settings.from_env(env)
        assert SECRET not in str(caught.value) and url not in str(caught.value)


@pytest.mark.parametrize("name", ["cii_dev_v1", "cii_prod_c2_v1_e1", "cii_x", "cii_" + "a" * 60])
def test_collection_names_that_follow_the_convention_are_accepted(name: str) -> None:
    assert validate_collection_name(name) == name
    assert qdrant_config(collection=name).collection == name


@pytest.mark.parametrize(
    "name",
    [
        "", " ", ".", "..", "%2e%2e", "odd/name ../x", "cii_dev/../x", "cii/dev", "cii\\dev",
        "cii_", "cii__x", "cii_x_", "_cii_x", "cii-dev-v1", "CII_DEV_V1", "cii_Dev", "cii_dev v1",
        "cii_dev\n", "cii_dev\x00", "cii_dev?x=1", "cii_dev#x", "cii_dév", "cii_dev١",
        "cii_" + "a" * 61, "dev_v1", "qdrant",
    ],
)
def test_other_collection_names_are_rejected(name: str) -> None:
    with pytest.raises(ConfigurationError, match="lower-case slug"):
        validate_collection_name(name)
    with pytest.raises(ConfigurationError):
        qdrant_config(collection=name)
    if name != name.strip():
        return  # Settings trims surrounding whitespace before validating
    with pytest.raises(ConfigurationError, match="CII_QDRANT_COLLECTION"):
        Settings.from_env({**BASE_ENV, "CII_QDRANT_COLLECTION": name})


def test_the_default_collection_name_conforms() -> None:
    assert Settings.from_env(BASE_ENV).qdrant_collection == "cii_dev_v1"
