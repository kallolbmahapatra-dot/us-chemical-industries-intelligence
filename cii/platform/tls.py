"""TLS context construction shared by the provider adapters (K §4, ADR-0013 decision 1).

Verification is always on: ``CERT_REQUIRED`` with hostname checking and TLS 1.2 or later. There is
deliberately no parameter that disables verification, and no process-wide ``SSL_CERT_FILE``
override is used, so a custom CA for one provider can never affect another provider's trust.
"""

from __future__ import annotations

import ssl


class TlsConfigurationError(ValueError):
    """Raised when a configured CA bundle cannot be loaded. The message never contains the path."""


def _harden(context: ssl.SSLContext) -> ssl.SSLContext:
    context.verify_mode = ssl.CERT_REQUIRED
    context.check_hostname = True
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


def default_verified_context() -> ssl.SSLContext:
    """System trust store only (K §4: default verification for Qdrant, Supabase, SEC)."""
    return _harden(ssl.create_default_context(purpose=ssl.Purpose.SERVER_AUTH))


def context_with_private_ca(ca_bundle_path: str) -> ssl.SSLContext:
    """System trust store plus one additional private CA bundle (K §4: IIT endpoint)."""
    if not ca_bundle_path or not ca_bundle_path.strip():
        raise TlsConfigurationError("A CA bundle path is required for this provider")
    context = default_verified_context()
    try:
        context.load_verify_locations(cafile=ca_bundle_path)
    except (OSError, ssl.SSLError, ValueError):
        raise TlsConfigurationError("The configured CA bundle could not be loaded") from None
    return _harden(context)


def has_tls_cause(exc: BaseException) -> bool:
    """True if an ``ssl.SSLError`` appears anywhere in the exception's cause/context chain."""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        if isinstance(current, ssl.SSLError):
            return True
        seen.add(id(current))
        current = current.__cause__ or current.__context__
    return False


__all__ = [
    "TlsConfigurationError",
    "context_with_private_ca",
    "default_verified_context",
    "has_tls_cause",
]
