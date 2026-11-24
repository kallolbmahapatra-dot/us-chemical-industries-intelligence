"""Environment-backed configuration for the CII M1 foundation.

Secrets are read only from process environment variables. This module does not
load .env files, print values, or provide secret-management functionality.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import urlparse


class ConfigurationError(ValueError):
    """Raised when a non-secret configuration value is invalid."""


def _required(env: Mapping[str, str], key: str, *, default: str | None = None) -> str:
    value = env.get(key, default)
    if value is None or not value.strip():
        raise ConfigurationError(f"Required configuration is missing: {key}")
    return value.strip()


def _optional(env: Mapping[str, str], key: str) -> str | None:
    value = env.get(key, "").strip()
    return value or None


def validate_https_base_url(value: str, label: str) -> str:
    """Return ``value`` if it is a plain absolute HTTPS base URL, else raise ``ConfigurationError``.

    A provider base URL is scheme, host, optional port and optional path, nothing else. User
    information would be sent to the host as HTTP Basic credentials by httpx and echoed by any
    ``repr`` or log of the URL; a query or fragment has no meaning in a base URL that paths are
    appended to. Whitespace and control characters are refused because parsers disagree about
    them. The message names ``label`` only and never echoes the value (it may hold a secret).
    """
    parsed = urlparse(value)
    try:
        port = parsed.port  # raises ValueError for a non-numeric or out-of-range port
    except ValueError:
        port = -1
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or port == -1
        or not value.isprintable()
        or any(character.isspace() or character == "\\" for character in value)
    ):
        raise ConfigurationError(f"{label} must be an absolute HTTPS URL")
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise ConfigurationError(f"{label} must not contain user information")
    if parsed.query or "?" in value:
        raise ConfigurationError(f"{label} must not contain a query string")
    if parsed.fragment or "#" in value:
        raise ConfigurationError(f"{label} must not contain a fragment")
    return value


_COLLECTION_NAME = re.compile(r"cii_[a-z0-9]+(?:_[a-z0-9]+)*")
_COLLECTION_NAME_MAX = 64


def validate_collection_name(name: str, label: str = "Qdrant collection name") -> str:
    """Return ``name`` if it follows conventions §6 (``cii_{env}_{index_id}``), else raise.

    The name becomes a URL path segment. An allowlist (lower-case slug with the ``cii_`` prefix)
    keeps dot segments, separators, whitespace and look-alike characters out of it, rather than
    relying on percent-encoding alone: ``..`` survives percent-encoding and would be resolved to
    ``/`` by the HTTP client, silently reading a different endpoint.
    """
    if len(name) > _COLLECTION_NAME_MAX or not _COLLECTION_NAME.fullmatch(name):
        raise ConfigurationError(
            f"{label} must be a lower-case slug that starts with 'cii_' "
            f"(letters, digits and single underscores, at most {_COLLECTION_NAME_MAX} characters)"
        )
    return name


def _https_url(env: Mapping[str, str], key: str, *, default: str) -> str:
    return validate_https_base_url(_required(env, key, default=default).rstrip("/"), key)


def _positive_int(env: Mapping[str, str], key: str, *, default: int) -> int:
    raw = _required(env, key, default=str(default))
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigurationError(f"{key} must be an integer") from exc
    if value <= 0:
        raise ConfigurationError(f"{key} must be greater than zero")
    return value


def _bounded_int(
    env: Mapping[str, str], key: str, *, default: int, minimum: int, maximum: int
) -> int:
    """Blank or absent means the default; anything else must be an integer within bounds."""
    raw = _optional(env, key)
    value = default if raw is None else _positive_int({key: raw}, key, default=default)
    if not minimum <= value <= maximum:
        raise ConfigurationError(f"{key} must be between {minimum} and {maximum}")
    return value


@dataclass(frozen=True, slots=True)
class Settings:
    """Validated, immutable runtime configuration; secret values are never rendered."""

    environment: str
    log_level: str
    sec_user_agent_org: str
    sec_user_agent_email: str
    iit_base_url: str
    iit_model: str
    iit_embedding_base_url: str
    iit_embedding_model: str
    iit_embedding_dimensions: int
    iit_embedding_timeout_seconds: int
    iit_api_key: str | None = field(repr=False)
    iit_ca_bundle_path: str | None
    qdrant_url: str | None
    qdrant_api_key: str | None = field(repr=False)
    qdrant_collection: str
    qdrant_dense_vector_name: str
    qdrant_dense_model: str
    qdrant_dense_dimensions: int
    qdrant_lexical_mode: str
    preflight_timeout_seconds: int
    # PR #5 integration foundation. TLS verification is not configurable anywhere: the IIT
    # client always verifies against system roots plus the IIT CA bundle, Qdrant against system
    # roots, and PostgreSQL always uses sslmode=verify-full.
    iit_connect_timeout_seconds: int
    qdrant_timeout_seconds: int
    database_url: str | None = field(repr=False)
    database_ssl_root_cert: str
    database_connect_timeout_seconds: int
    database_statement_timeout_ms: int

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        source = os.environ if env is None else env

        environment = _required(source, "CII_ENVIRONMENT", default="local").lower()
        if environment not in {"local", "test", "staging", "production"}:
            raise ConfigurationError(
                "CII_ENVIRONMENT must be local, test, staging, or production"
            )

        log_level = _required(source, "CII_LOG_LEVEL", default="INFO").upper()
        if log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ConfigurationError("CII_LOG_LEVEL is not a supported logging level")

        sec_org = _required(source, "CII_SEC_USER_AGENT_ORG")
        sec_email = _required(source, "CII_SEC_USER_AGENT_EMAIL")
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", sec_email):
            raise ConfigurationError("CII_SEC_USER_AGENT_EMAIL must be a valid email address")

        return cls(
            environment=environment,
            log_level=log_level,
            sec_user_agent_org=sec_org,
            sec_user_agent_email=sec_email,
            iit_base_url=_https_url(
                source,
                "CII_IIT_BASE_URL",
                default="https://103.42.50.41:1034/v1",
            ),
            iit_model=_required(source, "CII_IIT_MODEL", default="Qwen/Qwen3-8B"),
            iit_embedding_base_url=_https_url(
                source,
                "CII_IIT_EMBEDDING_BASE_URL",
                default="https://103.42.50.41:1035/v1",
            ),
            iit_embedding_model=_required(
                source, "CII_IIT_EMBEDDING_MODEL", default="BAAI/bge-small-en-v1.5"
            ),
            iit_embedding_dimensions=_positive_int(
                source, "CII_IIT_EMBEDDING_DIMENSIONS", default=384
            ),
            iit_embedding_timeout_seconds=_bounded_int(
                source, "CII_IIT_EMBEDDING_TIMEOUT_SECONDS", default=30, minimum=1, maximum=120
            ),
            iit_api_key=_optional(source, "CII_IIT_API_KEY"),
            iit_ca_bundle_path=_optional(source, "CII_IIT_CA_BUNDLE_PATH"),
            qdrant_url=(
                _https_url(source, "CII_QDRANT_URL", default=source["CII_QDRANT_URL"])
                if _optional(source, "CII_QDRANT_URL")
                else None
            ),
            qdrant_api_key=_optional(source, "CII_QDRANT_API_KEY"),
            qdrant_collection=validate_collection_name(
                _required(source, "CII_QDRANT_COLLECTION", default="cii_dev_v1"),
                "CII_QDRANT_COLLECTION",
            ),
            qdrant_dense_vector_name=_required(
                source, "CII_QDRANT_DENSE_VECTOR_NAME", default="dense"
            ),
            qdrant_dense_model=_required(
                source,
                "CII_QDRANT_DENSE_MODEL",
                default="BAAI/bge-small-en-v1.5",
            ),
            qdrant_dense_dimensions=_positive_int(
                source, "CII_QDRANT_DENSE_DIMENSIONS", default=384
            ),
            qdrant_lexical_mode=_required(
                source,
                "CII_QDRANT_LEXICAL_MODE",
                default="qdrant_fulltext_bm25",
            ),
            preflight_timeout_seconds=_positive_int(
                source, "CII_PREFLIGHT_TIMEOUT_SECONDS", default=10
            ),
            iit_connect_timeout_seconds=_bounded_int(
                source, "CII_IIT_CONNECT_TIMEOUT_SECONDS", default=10, minimum=1, maximum=60
            ),
            qdrant_timeout_seconds=_bounded_int(
                source, "CII_QDRANT_TIMEOUT_SECONDS", default=10, minimum=1, maximum=60
            ),
            database_url=_optional(source, "CII_DATABASE_URL"),
            database_ssl_root_cert=_optional(source, "CII_DATABASE_SSL_ROOT_CERT") or "system",
            database_connect_timeout_seconds=_bounded_int(
                source,
                "CII_DATABASE_CONNECT_TIMEOUT_SECONDS",
                default=10,
                minimum=1,
                maximum=60,
            ),
            database_statement_timeout_ms=_bounded_int(
                source,
                "CII_DATABASE_STATEMENT_TIMEOUT_MS",
                default=30000,
                minimum=1,
                maximum=600000,
            ),
        )

    @property
    def sec_user_agent(self) -> str:
        return f"{self.sec_user_agent_org} {self.sec_user_agent_email}"

    def missing_iit_requirements(self) -> tuple[str, ...]:
        missing: list[str] = []
        if not self.iit_api_key:
            missing.append("CII_IIT_API_KEY")
        if not self.iit_ca_bundle_path:
            missing.append("CII_IIT_CA_BUNDLE_PATH")
        return tuple(missing)

    def missing_qdrant_requirements(self) -> tuple[str, ...]:
        missing: list[str] = []
        if not self.qdrant_url:
            missing.append("CII_QDRANT_URL")
        if not self.qdrant_api_key:
            missing.append("CII_QDRANT_API_KEY")
        return tuple(missing)

    def missing_database_requirements(self) -> tuple[str, ...]:
        return () if self.database_url else ("CII_DATABASE_URL",)
