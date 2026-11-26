"""Start-up review of the configuration of a production process.

Two different questions are kept apart:

* **Is it safe to start?** ``error`` findings. A process in ``CII_ENVIRONMENT=production`` that
  would expose internal routes, hold no session key, store artifacts on a local disk or log at
  DEBUG level refuses to start (exit code 78), instead of starting and being unsafe.
* **Is the product complete?** ``warning`` and ``info`` findings. Research chat, index builds, SEC
  ingestion and live writes stay off until the owner decisions of ADR-0017 are made. A process
  that lacks them starts, reports what is disabled, and says so to visitors (the status page);
  it is never made to fail because a feature is awaiting an owner decision.

Findings contain a fixed code and a sentence that names variables, never values.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from cii.config import Settings

Severity = Literal["error", "warning", "info"]
Role = Literal["web", "api", "worker"]

_PLACEHOLDER_EMAIL_DOMAINS = frozenset(
    {"example.com", "example.org", "example.net", "example.invalid", "localhost", "invalid"}
)


@dataclass(frozen=True, slots=True)
class Finding:
    severity: Severity
    code: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {"severity": self.severity, "code": self.code, "message": self.message}


def _loopback_origin(origin: str) -> bool:
    host = urlsplit(origin).hostname or ""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def review_settings(
    settings: Settings, env: Mapping[str, str], *, role: Role = "web"
) -> list[Finding]:
    """Review ``settings`` for a process of ``role``. Pure: reads nothing, contacts nothing."""
    production = settings.environment == "production"
    findings: list[Finding] = []

    def problem(code: str, message: str) -> None:
        findings.append(Finding("error" if production else "warning", code, message))

    def note(severity: Severity, code: str, message: str) -> None:
        findings.append(Finding(severity, code, message))

    # --- safe to start -----------------------------------------------------------------------
    if role in ("web", "api") and settings.session_hmac_key is None:
        problem("session_key_missing", "CII_SESSION_HMAC_KEY is not set.")
    if settings.database_url is None:
        problem("database_missing", "CII_DATABASE_URL is not set.")
    if settings.object_store_provider == "local":
        problem(
            "object_store_local",
            "CII_OBJECT_STORE_PROVIDER=local keeps artifacts on a container disk; use s3.",
        )
    elif missing := settings.missing_object_store_requirements():
        problem("object_store_incomplete", "Object storage lacks: " + ", ".join(missing) + ".")
    if role in ("web", "api") and settings.api_internal_routes_enabled:
        problem(
            "internal_routes_enabled",
            "CII_API_INTERNAL_ROUTES_ENABLED must be false in production (the internal routes "
            "are not the public contract).",
        )
    if settings.log_level == "DEBUG":
        problem("log_level_debug", "CII_LOG_LEVEL=DEBUG is not allowed in production.")
    for origin in settings.api_cors_origins:
        if origin.startswith("http://") and not _loopback_origin(origin):
            problem(
                "cors_plain_http_origin",
                "CII_API_CORS_ORIGINS lists a non-loopback http:// origin; use https origins.",
            )
    email = settings.sec_user_agent_email.rsplit("@", 1)[-1].lower()
    if email in _PLACEHOLDER_EMAIL_DOMAINS or "replace-with" in settings.sec_user_agent_email:
        if settings.sec_egress_authorized:
            problem(
                "sec_contact_placeholder",
                "CII_SEC_USER_AGENT_EMAIL is a placeholder while SEC egress is authorized; the "
                "SEC requires a monitored contact address.",
            )
        else:
            note(
                "warning",
                "sec_contact_placeholder",
                "CII_SEC_USER_AGENT_EMAIL is a placeholder; set the approved contact before "
                "authorizing SEC egress.",
            )

    # --- visitor limits and the proxy chain ---------------------------------------------------
    if role == "web":
        ui_hops = env.get("CII_UI_TRUSTED_PROXY_HOPS", "0").strip() or "0"
        if ui_hops == "0":
            note(
                "warning",
                "visitor_address_unknown",
                "CII_UI_TRUSTED_PROXY_HOPS is 0: the API sees one client address for all "
                "visitors, so its per-client limit is shared and cannot tell visitors apart. "
                "Measure the hosting edge's X-Forwarded-For depth and set it "
                "(docs/deployment/DEPLOYMENT_GUIDE.md).",
            )
        elif env.get("CII_API_TRUSTED_PROXY_HOPS", "").strip() not in ("", "1"):
            # Unset is fine: in the web role the entrypoint defaults the API to one trusted hop.
            problem(
                "proxy_hops_mismatch",
                "CII_UI_TRUSTED_PROXY_HOPS is set but CII_API_TRUSTED_PROXY_HOPS is not 1: "
                "the UI forwards exactly one address to the API.",
            )
    elif role == "api" and settings.api_trusted_proxy_hops == 0:
        note(
            "warning",
            "api_proxy_hops_zero",
            "CII_API_TRUSTED_PROXY_HOPS is 0: behind a proxy, all clients share one rate-limit "
            "bucket.",
        )

    # --- complete / degraded ------------------------------------------------------------------
    if role in ("web", "api"):
        if settings.missing_iit_requirements():
            note("warning", "chat_not_configured", "Research chat is off: the IIT chat key or CA is missing.")
        elif settings.iit_chat_max_context_tokens is None:
            note(
                "warning",
                "chat_context_unset",
                "Research chat is off: CII_IIT_CHAT_MAX_CONTEXT_TOKENS (owner decision) is unset.",
            )
        if settings.missing_qdrant_requirements():
            note("warning", "qdrant_not_configured", "Retrieval is off: the Qdrant URL or key is missing.")
        if settings.dense_layout is None or settings.dense_unit_token_budget is None:
            note(
                "warning",
                "dense_units_undecided",
                "Retrieval stays off until CII_DENSE_LAYOUT and CII_DENSE_UNIT_TOKEN_BUDGET "
                "(owner decisions D06) are set.",
            )
    if settings.missing_iit_embedding_requirements():
        note("warning", "embeddings_not_configured", "Embeddings are off: the IIT embedding key or CA is missing.")
    if (
        settings.iit_api_key
        and settings.iit_embedding_api_key
        and settings.iit_api_key == settings.iit_embedding_api_key
    ):
        note(
            "warning",
            "chat_embedding_key_reused",
            "The chat and embedding services use the same key; they are separate services with "
            "separate credentials.",
        )
    if (
        settings.iit_ca_bundle_path
        and settings.iit_ca_bundle_path == settings.iit_embedding_ca_bundle_path
    ):
        note(
            "warning",
            "chat_embedding_ca_reused",
            "The chat and embedding services use the same CA file; they use separate CAs.",
        )
    if settings.database_ssl_root_cert == "system":
        note(
            "info",
            "database_system_trust",
            "The database certificate is verified against the system trust store; Supabase "
            "needs its CA (CII_DATABASE_SSL_ROOT_CERT_PEM).",
        )
    if settings.retention_visitor_days is None:
        note(
            "warning",
            "visitor_retention_unset",
            "CII_RETENTION_VISITOR_DAYS (owner decision D-24) is unset: visitor records are not "
            "deleted by the retention job. Public launch needs an approved period.",
        )
    if not settings.sec_egress_authorized:
        note("info", "sec_egress_off", "SEC egress is not authorized; no ingestion can run.")
    if not settings.object_store_writes_authorized and settings.object_store_provider != "local":
        note("info", "object_writes_off", "Object-store writes are not authorized.")
    if settings.qdrant_write_authorized_collection is None:
        note("info", "qdrant_writes_off", "Qdrant writes are not authorized.")
    return findings


def blocking(findings: Sequence[Finding]) -> list[Finding]:
    return [finding for finding in findings if finding.severity == "error"]


__all__ = ["Finding", "Role", "Severity", "blocking", "review_settings"]
