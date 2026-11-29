"""Environment-backed configuration for CII.

Secrets are read only from process environment variables. This module does not
load .env files, print values, or provide secret-management functionality.

Provider separation (ADR-0017): the IIT chat service and the IIT embedding service are two
different services with their own base URL, API key and private CA certificate. Neither falls
back to the other's credential or certificate.

Live-operation gates (ADR-0017, authority and release gates): writes to Qdrant collections and
to object storage, and SEC egress, are refused unless the matching ``*_AUTHORIZED_*`` variable
names the exact target. The defaults authorize nothing.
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


def _optional_bounded_int(
    env: Mapping[str, str], key: str, *, minimum: int, maximum: int
) -> int | None:
    """Blank or absent means "not set" (``None``); there is deliberately no default."""
    raw = _optional(env, key)
    if raw is None:
        return None
    return _bounded_int({key: raw}, key, default=minimum, minimum=minimum, maximum=maximum)


def _non_negative_int(env: Mapping[str, str], key: str, *, default: int, maximum: int) -> int:
    """Blank or absent means the default; zero is allowed (unlike ``_bounded_int``)."""
    raw = _optional(env, key)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigurationError(f"{key} must be an integer") from exc
    if not 0 <= value <= maximum:
        raise ConfigurationError(f"{key} must be between 0 and {maximum}")
    return value


def _flag(env: Mapping[str, str], key: str, *, default: bool = False) -> bool:
    raw = _optional(env, key)
    if raw is None:
        return default
    lowered = raw.lower()
    if lowered in {"1", "true", "yes", "on"}:
        return True
    if lowered in {"0", "false", "no", "off"}:
        return False
    raise ConfigurationError(f"{key} must be true or false")


_ORIGIN = re.compile(r"^https?://[A-Za-z0-9.-]+(:[0-9]{1,5})?$")
_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")
_BUCKET_NAME = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
_MIN_HMAC_KEY_CHARS = 32


def _origins(env: Mapping[str, str], key: str) -> tuple[str, ...]:
    """Comma-separated exact browser origins; ``*`` is refused (no wildcard CORS)."""
    raw = _optional(env, key)
    if raw is None:
        return ()
    origins = tuple(part.strip().rstrip("/") for part in raw.split(",") if part.strip())
    for origin in origins:
        if not _ORIGIN.fullmatch(origin):
            raise ConfigurationError(f"{key} must list exact http(s) origins without a path")
    return origins


def _object_store_provider(env: Mapping[str, str]) -> str:
    provider = (_optional(env, "CII_OBJECT_STORE_PROVIDER") or "s3").lower()
    if provider not in {"s3", "local"}:
        raise ConfigurationError("CII_OBJECT_STORE_PROVIDER must be s3 or local")
    return provider


def _bucket(env: Mapping[str, str], key: str) -> str | None:
    value = _optional(env, key)
    if value is None:
        return None
    if not _BUCKET_NAME.fullmatch(value) or ".." in value:
        raise ConfigurationError(
            f"{key} must be a bucket name of 3 to 63 lower-case letters, digits, dots or hyphens"
        )
    return value


def _sha256(env: Mapping[str, str], key: str) -> str | None:
    value = _optional(env, key)
    if value is None:
        return None
    if not _SHA256_HEX.fullmatch(value):
        raise ConfigurationError(f"{key} must be 64 lower-case hexadecimal characters")
    return value


def _hmac_key(env: Mapping[str, str], key: str) -> str | None:
    """A secret used only to derive opaque visitor references; the value is never rendered."""
    value = _optional(env, key)
    if value is None:
        return None
    if len(value) < _MIN_HMAC_KEY_CHARS:
        raise ConfigurationError(f"{key} must be at least {_MIN_HMAC_KEY_CHARS} characters long")
    return value


def _ciks(env: Mapping[str, str], key: str) -> tuple[str, ...]:
    """Comma-separated CIKs (up to ten digits each), zero-padded, duplicates removed."""
    raw = _optional(env, key)
    if raw is None:
        return ()
    ciks: list[str] = []
    for part in raw.split(","):
        value = part.strip()
        if not value:
            continue
        if not value.isdigit() or len(value) > 10:
            raise ConfigurationError(f"{key} must list CIKs of up to ten digits")
        ciks.append(value.zfill(10))
    return tuple(dict.fromkeys(ciks))


DENSE_LAYOUTS = ("multivector_maxsim", "single_vector")


def _dense_layout(env: Mapping[str, str], key: str) -> str | None:
    value = _optional(env, key)
    if value is None:
        return None
    if value not in DENSE_LAYOUTS:
        raise ConfigurationError(f"{key} must be one of: " + ", ".join(DENSE_LAYOUTS))
    return value



_KNOWN_CHUNKERS = ("c1_fixed_window_v1", "c2_section_recursive_v1", "c3_section_paragraph_table_v1")


def _chunker_ids(env: Mapping[str, str], key: str) -> tuple[str, ...]:
    raw = env.get(key, "").strip()
    if not raw:
        return ()
    ids = tuple(dict.fromkeys(part.strip() for part in raw.split(",") if part.strip()))
    unknown = [chunker for chunker in ids if chunker not in _KNOWN_CHUNKERS]
    if unknown:
        raise ConfigurationError(f"{key} names an unknown chunker")
    if "c2_section_recursive_v1" not in ids:
        raise ConfigurationError(f"{key} must include c2_section_recursive_v1 (the cited chunker)")
    return ids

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
    # IIT embedding service: its own credential and CA, never the chat service's (ADR-0017).
    # ``iit_embedding_model`` is the canonical model identity recorded in index manifests;
    # ``iit_embedding_wire_model`` is the model name the service documents for requests.
    iit_embedding_api_key: str | None = field(default=None, repr=False)
    iit_embedding_ca_bundle_path: str | None = None
    iit_embedding_wire_model: str = "bge-small-en-v1.5"
    # IIT chat: one active request per shared key; CII owns queueing and bounded retry.
    iit_chat_max_retries: int = 3
    iit_chat_queue_wait_seconds: int = 120
    iit_chat_requests_per_minute: int = 60
    # Measured context window of the chat model (preflight, H §7). No default: the research
    # agent is not built until it is known.
    iit_chat_max_context_tokens: int | None = None
    # Qwen3 thinking mode off (the ``/no_think`` soft switch); default on for Qwen3 models.
    iit_chat_disable_thinking: bool = False
    # Object storage (ADR-0017 D-07: Supabase Storage through its S3-compatible API).
    object_store_provider: str = "s3"
    object_store_endpoint_url: str | None = None
    object_store_region: str | None = None
    object_store_bucket: str | None = None
    object_store_access_key_id: str | None = field(default=None, repr=False)
    object_store_secret_access_key: str | None = field(default=None, repr=False)
    object_store_local_root: str | None = None
    object_store_timeout_seconds: int = 60
    # Live-operation gates: each names the exact target that may be written; default none.
    object_store_write_authorized_bucket: str | None = None
    qdrant_write_authorized_collection: str | None = None
    sec_egress_authorized: bool = False
    # SEC fair access (specs/sec_access_policy): shared limiter below the SEC maximum.
    sec_requests_per_second: int = 5
    # D06 dense units: no default budget. The numeric budget needs owner approval (ADR-0017 D-02).
    dense_unit_token_budget: int | None = None
    bge_tokenizer_path: str | None = None
    bge_tokenizer_sha256: str | None = None
    # D06 physical layout of dense units in Qdrant: no default (open owner gate, AMB-08).
    dense_layout: str | None = None
    # Process-local working directory (SEC staging and response cache); a private temporary
    # directory is created when unset.
    work_dir: str | None = None
    # Public API (ADR-0017 D-01: anonymous access with advisory, limits and abuse controls).
    session_hmac_key: str | None = field(default=None, repr=False)
    api_cors_origins: tuple[str, ...] = ()
    api_max_request_bytes: int = 32768
    api_requests_per_minute: int = 60
    api_session_questions_per_hour: int = 20
    api_trusted_proxy_hops: int = 0
    api_advisory_version: str = "advisory.v1"
    api_session_ttl_hours: int = 24
    # The backend's original HTTP routes, kept under /api/internal/v1 during the ADR-0018 transition.
    # Default: on outside production, off in production.
    api_internal_routes_enabled: bool = True
    # Discovery seed universe (operator bootstrap): CIKs that discovery scans in addition to known
    # and nominated issuers. Each still passes the eligibility rules; empty means none.
    discovery_seed_ciks: tuple[str, ...] = ()
    # Free-tier storage (capstone capacity gate, 2026-11-30). Chunkers the ingestion runs by default:
    # empty = all three (C1, C2, C3, needed by the chunker evaluation); production serves and cites
    # C2 only, so it can run C2 alone (C1/C3 are rebuildable from the stored filing artifacts).
    ingest_chunker_ids: tuple[str, ...] = ()
    # False: discovery records issuers that are not SEC-active (deregistered, inactive, never
    # periodic) with their status and submissions snapshot but without their filing-row history,
    # which no research, availability or catalogue view of an inactive issuer reads.
    discovery_track_inactive_filings: bool = True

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
            iit_chat_disable_thinking=_flag(
                source,
                "CII_IIT_CHAT_DISABLE_THINKING",
                default=_required(source, "CII_IIT_MODEL", default="Qwen/Qwen3-8B")
                .lower()
                .startswith("qwen/qwen3"),
            ),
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
            iit_embedding_api_key=_optional(source, "CII_IIT_EMBEDDING_API_KEY"),
            iit_embedding_ca_bundle_path=_optional(source, "CII_IIT_EMBEDDING_CA_BUNDLE_PATH"),
            iit_embedding_wire_model=(
                _optional(source, "CII_IIT_EMBEDDING_WIRE_MODEL") or "bge-small-en-v1.5"
            ),
            iit_chat_max_retries=_non_negative_int(
                source, "CII_IIT_CHAT_MAX_RETRIES", default=3, maximum=5
            ),
            iit_chat_queue_wait_seconds=_bounded_int(
                source, "CII_IIT_CHAT_QUEUE_WAIT_SECONDS", default=120, minimum=1, maximum=600
            ),
            iit_chat_requests_per_minute=_bounded_int(
                source, "CII_IIT_CHAT_REQUESTS_PER_MINUTE", default=60, minimum=1, maximum=60
            ),
            object_store_provider=_object_store_provider(source),
            object_store_endpoint_url=(
                _https_url(
                    source,
                    "CII_OBJECT_STORE_ENDPOINT_URL",
                    default=source["CII_OBJECT_STORE_ENDPOINT_URL"],
                )
                if _optional(source, "CII_OBJECT_STORE_ENDPOINT_URL")
                else None
            ),
            object_store_region=_optional(source, "CII_OBJECT_STORE_REGION"),
            object_store_bucket=_bucket(source, "CII_OBJECT_STORE_BUCKET"),
            object_store_access_key_id=_optional(source, "CII_OBJECT_STORE_ACCESS_KEY_ID"),
            object_store_secret_access_key=_optional(source, "CII_OBJECT_STORE_SECRET_ACCESS_KEY"),
            object_store_local_root=_optional(source, "CII_OBJECT_STORE_LOCAL_ROOT"),
            object_store_timeout_seconds=_bounded_int(
                source, "CII_OBJECT_STORE_TIMEOUT_SECONDS", default=60, minimum=1, maximum=120
            ),
            object_store_write_authorized_bucket=_bucket(
                source, "CII_OBJECT_STORE_WRITE_AUTHORIZED_BUCKET"
            ),
            qdrant_write_authorized_collection=(
                validate_collection_name(
                    source["CII_QDRANT_WRITE_AUTHORIZED_COLLECTION"].strip(),
                    "CII_QDRANT_WRITE_AUTHORIZED_COLLECTION",
                )
                if _optional(source, "CII_QDRANT_WRITE_AUTHORIZED_COLLECTION")
                else None
            ),
            sec_egress_authorized=_flag(source, "CII_SEC_EGRESS_AUTHORIZED"),
            sec_requests_per_second=_bounded_int(
                source, "CII_SEC_REQUESTS_PER_SECOND", default=5, minimum=1, maximum=9
            ),
            dense_unit_token_budget=_optional_bounded_int(
                source, "CII_DENSE_UNIT_TOKEN_BUDGET", minimum=16, maximum=511
            ),
            bge_tokenizer_path=_optional(source, "CII_BGE_TOKENIZER_PATH"),
            bge_tokenizer_sha256=_sha256(source, "CII_BGE_TOKENIZER_SHA256"),
            dense_layout=_dense_layout(source, "CII_DENSE_LAYOUT"),
            iit_chat_max_context_tokens=_optional_bounded_int(
                source, "CII_IIT_CHAT_MAX_CONTEXT_TOKENS", minimum=1024, maximum=1_048_576
            ),
            work_dir=_optional(source, "CII_WORK_DIR"),
            session_hmac_key=_hmac_key(source, "CII_SESSION_HMAC_KEY"),
            api_cors_origins=_origins(source, "CII_API_CORS_ORIGINS"),
            api_max_request_bytes=_bounded_int(
                source, "CII_API_MAX_REQUEST_BYTES", default=32768, minimum=1024, maximum=1048576
            ),
            api_requests_per_minute=_bounded_int(
                source, "CII_API_REQUESTS_PER_MINUTE", default=60, minimum=1, maximum=6000
            ),
            api_session_questions_per_hour=_bounded_int(
                source, "CII_API_SESSION_QUESTIONS_PER_HOUR", default=20, minimum=1, maximum=1000
            ),
            api_trusted_proxy_hops=_non_negative_int(
                source, "CII_API_TRUSTED_PROXY_HOPS", default=0, maximum=5
            ),
            api_advisory_version=_optional(source, "CII_API_ADVISORY_VERSION") or "advisory.v1",
            api_session_ttl_hours=_bounded_int(
                source, "CII_API_SESSION_TTL_HOURS", default=24, minimum=1, maximum=720
            ),
            api_internal_routes_enabled=_flag(
                source, "CII_API_INTERNAL_ROUTES_ENABLED", default=environment != "production"
            ),
            discovery_seed_ciks=_ciks(source, "CII_DISCOVERY_SEED_CIKS"),
            ingest_chunker_ids=_chunker_ids(source, "CII_INGEST_CHUNKERS"),
            discovery_track_inactive_filings=_flag(
                source, "CII_DISCOVERY_TRACK_INACTIVE_FILINGS", default=True
            ),
        )

    @property
    def sec_user_agent(self) -> str:
        return f"{self.sec_user_agent_org} {self.sec_user_agent_email}"

    def missing_iit_requirements(self) -> tuple[str, ...]:
        """Chat service requirements only; the embedding service has its own (below)."""
        missing: list[str] = []
        if not self.iit_api_key:
            missing.append("CII_IIT_API_KEY")
        if not self.iit_ca_bundle_path:
            missing.append("CII_IIT_CA_BUNDLE_PATH")
        return tuple(missing)

    def missing_iit_embedding_requirements(self) -> tuple[str, ...]:
        """Embedding service requirements. The chat key and CA are never used as a fallback."""
        missing: list[str] = []
        if not self.iit_embedding_api_key:
            missing.append("CII_IIT_EMBEDDING_API_KEY")
        if not self.iit_embedding_ca_bundle_path:
            missing.append("CII_IIT_EMBEDDING_CA_BUNDLE_PATH")
        return tuple(missing)

    def missing_object_store_requirements(self) -> tuple[str, ...]:
        if self.object_store_provider == "local":
            return () if self.object_store_local_root else ("CII_OBJECT_STORE_LOCAL_ROOT",)
        names = (
            ("CII_OBJECT_STORE_ENDPOINT_URL", self.object_store_endpoint_url),
            ("CII_OBJECT_STORE_REGION", self.object_store_region),
            ("CII_OBJECT_STORE_BUCKET", self.object_store_bucket),
            ("CII_OBJECT_STORE_ACCESS_KEY_ID", self.object_store_access_key_id),
            ("CII_OBJECT_STORE_SECRET_ACCESS_KEY", self.object_store_secret_access_key),
        )
        return tuple(name for name, value in names if not value)

    def missing_session_requirements(self) -> tuple[str, ...]:
        return () if self.session_hmac_key else ("CII_SESSION_HMAC_KEY",)

    @property
    def object_store_writes_authorized(self) -> bool:
        """True only when the gate names exactly the configured bucket (or local volume)."""
        if self.object_store_provider == "local":
            return self.object_store_local_root is not None
        return (
            self.object_store_bucket is not None
            and self.object_store_write_authorized_bucket == self.object_store_bucket
        )

    def qdrant_writes_authorized_for(self, collection: str) -> bool:
        """True only when the gate names exactly this collection. The default names none."""
        return (
            self.qdrant_write_authorized_collection is not None
            and self.qdrant_write_authorized_collection == collection
        )

    def missing_qdrant_requirements(self) -> tuple[str, ...]:
        missing: list[str] = []
        if not self.qdrant_url:
            missing.append("CII_QDRANT_URL")
        if not self.qdrant_api_key:
            missing.append("CII_QDRANT_API_KEY")
        return tuple(missing)

    def missing_database_requirements(self) -> tuple[str, ...]:
        return () if self.database_url else ("CII_DATABASE_URL",)
