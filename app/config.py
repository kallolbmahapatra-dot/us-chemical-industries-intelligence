"""UI settings, read from process environment variables only (no ``.env`` auto-loading, no secrets).

========================  =========================  ===============================================
Variable                  Default                    Meaning
========================  =========================  ===============================================
``CII_UI_API_MODE``       ``mock``                   ``mock`` (synthetic fixtures) or ``live``.
``CII_API_BASE_URL``      ``http://127.0.0.1:8000``  Backend origin (path ``/api/v1`` is appended).
``CII_UI_API_TIMEOUT_S``  ``20``                     Read timeout per request, 1-120 s.
``CII_UI_CA_BUNDLE_PATH`` unset                      Optional private CA bundle for an https backend.
``CII_ENVIRONMENT``       ``local``                  ``production`` refuses to start in mock mode.
``CII_UI_TRUSTED_PROXY_HOPS``  ``0``                 Proxies in front of the UI whose ``X-Forwarded-For`` entry is trusted (0-5);
                                                     0 forwards no visitor address (see ``app.api.visitor_address``).
========================  =========================  ===============================================

The UI never reads an IIT, Qdrant, Supabase or SEC credential: those belong to the backend. TLS verification
is always on; there is no setting to turn it off. A plain-http backend is accepted only on a loopback host.
"""

from __future__ import annotations

import ipaddress
import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

ApiMode = Literal["mock", "live"]


class UiConfigError(ValueError):
    """Invalid UI configuration. The message never echoes a value that could be a secret."""


@dataclass(frozen=True)
class UiSettings:
    api_mode: ApiMode = "mock"
    api_base_url: str = "http://127.0.0.1:8000"
    api_timeout_seconds: float = 20.0
    ca_bundle_path: str | None = None
    environment: str = "local"
    # Proxies in front of the UI that the deployment controls. 0 = forward no visitor address.
    trusted_proxy_hops: int = 0
    # Opt-in measurement aid: log how many X-Forwarded-For entries a visit carries (a count, never an address).
    diagnose_forwarded_for: bool = False
    # Freshness policy (seconds). Explicit and visible: pages show the age of what they display.
    ttl_status_seconds: int = 30
    ttl_catalogue_seconds: int = 300
    ttl_static_seconds: int = 3600
    max_stale_seconds: int = 3600
    # Bounded research polling.
    poll_max_interval_seconds: float = 5.0

    @property
    def is_mock(self) -> bool:
        return self.api_mode == "mock"


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def validate_base_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise UiConfigError("CII_API_BASE_URL must be an http(s) URL with a host name.")
    if parts.username or parts.password:
        raise UiConfigError("CII_API_BASE_URL must not contain credentials.")
    if parts.query or parts.fragment or parts.path not in ("", "/"):
        raise UiConfigError("CII_API_BASE_URL must be an origin only (no path, query or fragment).")
    if parts.scheme == "http" and not _is_loopback(parts.hostname):
        raise UiConfigError("A non-loopback backend must use https; plain http is allowed for localhost only.")
    return f"{parts.scheme}://{parts.netloc}"


def load_settings(env: Mapping[str, str] | None = None) -> UiSettings:
    env = os.environ if env is None else env
    mode = env.get("CII_UI_API_MODE", "mock").strip().lower()
    if mode not in ("mock", "live"):
        raise UiConfigError("CII_UI_API_MODE must be 'mock' or 'live'.")
    environment = env.get("CII_ENVIRONMENT", "local").strip().lower() or "local"
    if mode == "mock" and environment == "production":
        raise UiConfigError(
            "Mock (synthetic) API mode is not allowed when CII_ENVIRONMENT=production. "
            "Set CII_UI_API_MODE=live and CII_API_BASE_URL."
        )
    base_url = validate_base_url(env.get("CII_API_BASE_URL", "http://127.0.0.1:8000").strip())
    raw_timeout = env.get("CII_UI_API_TIMEOUT_S", "20").strip()
    try:
        timeout = float(raw_timeout)
    except ValueError as exc:
        raise UiConfigError("CII_UI_API_TIMEOUT_S must be a number of seconds.") from exc
    if not 1 <= timeout <= 120:
        raise UiConfigError("CII_UI_API_TIMEOUT_S must be between 1 and 120.")
    ca = env.get("CII_UI_CA_BUNDLE_PATH", "").strip() or None
    raw_hops = env.get("CII_UI_TRUSTED_PROXY_HOPS", "0").strip() or "0"
    if not raw_hops.isdigit() or not 0 <= int(raw_hops) <= 5:
        raise UiConfigError("CII_UI_TRUSTED_PROXY_HOPS must be a whole number from 0 to 5.")
    raw_diag = env.get("CII_UI_DIAGNOSE_FORWARDED_FOR", "false").strip().lower() or "false"
    if raw_diag not in ("true", "false"):
        raise UiConfigError("CII_UI_DIAGNOSE_FORWARDED_FOR must be true or false.")
    return UiSettings(
        api_mode=mode,  # type: ignore[arg-type]
        api_base_url=base_url,
        api_timeout_seconds=timeout,
        ca_bundle_path=ca,
        environment=environment,
        trusted_proxy_hops=int(raw_hops),
        diagnose_forwarded_for=raw_diag == "true",
    )
