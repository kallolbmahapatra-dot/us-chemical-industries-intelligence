"""TLS context construction (K §4, T-15; ADR-0013 decision 1)."""

from __future__ import annotations

import ssl

import pytest

from cii.platform.tls import (
    TlsConfigurationError,
    context_with_private_ca,
    default_verified_context,
    has_tls_cause,
)
from tests.helpers import TEST_CA_BUNDLE


def _assert_verifying(context: ssl.SSLContext) -> None:
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True
    assert context.minimum_version >= ssl.TLSVersion.TLSv1_2


def test_default_context_verifies_certificates_and_hostnames() -> None:
    _assert_verifying(default_verified_context())


def test_private_ca_context_keeps_verification_and_loads_the_bundle(ca_bundle_loads) -> None:
    context = context_with_private_ca(TEST_CA_BUNDLE)
    _assert_verifying(context)
    # The configured bundle was loaded into this very context (independent of whether the
    # machine's trust store already contains the same certificates).
    assert (context, TEST_CA_BUNDLE) in ca_bundle_loads
    assert context.cert_store_stats()["x509_ca"] >= 1


@pytest.mark.parametrize("path_kind", ["missing", "garbage", "empty"])
def test_unloadable_bundle_fails_without_echoing_the_path(tmp_path, path_kind: str) -> None:
    if path_kind == "missing":
        path = str(tmp_path / "secret-location" / "ca.crt")
    elif path_kind == "garbage":
        garbage = tmp_path / "secret-location-ca.crt"
        garbage.write_text("not a certificate", encoding="utf-8")
        path = str(garbage)
    else:
        path = "  "
    with pytest.raises(TlsConfigurationError) as caught:
        context_with_private_ca(path)
    assert "secret-location" not in str(caught.value)
    assert caught.value.__cause__ is None


def test_has_tls_cause_walks_cause_and_context_chains() -> None:
    try:
        try:
            raise ssl.SSLCertVerificationError("certificate verify failed")
        except ssl.SSLError as inner:
            raise ConnectionError("wrapped") from inner
    except ConnectionError as outer:
        assert has_tls_cause(outer)
    assert not has_tls_cause(ConnectionError("plain"))
