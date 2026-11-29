"""Provider adapters built from ``Settings`` (part of the composition root).

Each builder returns ``None`` when its provider is not configured, so the application can start
with any subset of providers and report the rest as ``not_configured``. Nothing here contacts a
provider: adapters connect lazily on first use. The live-operation gates of ADR-0017 are wired
here and nowhere else:

* object-store writes  -> ``Settings.object_store_writes_authorized``
* Qdrant writes        -> ``Settings.qdrant_writes_authorized_for``
* SEC egress           -> ``Settings.sec_egress_authorized``

The IIT chat adapter is always wrapped in the single-request queue for its service-and-key pair
(``cii.platform.models.queue``), and the embedding adapter in the order-preserving batcher, so no
caller can bypass the shared-key limits.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from cii.config import Settings
from cii.contracts.errors import CIIError
from cii.platform.db import DatabaseConfig, SqlAlchemyDatabase
from cii.platform.models.embedding_batch import BatchingEmbedder
from cii.platform.models.gateway import ChatModel
from cii.platform.models.iit_chat import IITChatConfig, IITChatModel
from cii.platform.models.iit_embeddings import IITEmbeddingConfig, IITEmbeddingModel
from cii.platform.models.queue import QueuedChatModel, QueuePolicy, gate_identity
from cii.platform.models.tokenizer import (
    KNOWN_REVISIONS,
    PinnedTokenizer,
    TokenCounter,
    TokenizerUnavailable,
)
from cii.platform.objectstore.base import ObjectStore
from cii.platform.objectstore.local import LocalObjectStore
from cii.platform.objectstore.s3 import S3ObjectStore, S3ObjectStoreConfig

_log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class StorageTarget:
    """Where artifact bytes live; recorded on every ``storage_location`` row."""

    provider: str  # StorageProvider value: "s3" | "local"
    bucket: str  # bucket or local volume name


def build_database(settings: Settings) -> SqlAlchemyDatabase | None:
    if settings.missing_database_requirements():
        return None
    return SqlAlchemyDatabase(DatabaseConfig.from_settings(settings))


def build_chat_model(settings: Settings) -> ChatModel | None:
    if settings.missing_iit_requirements():
        return None
    config = IITChatConfig.from_settings(settings)
    try:
        inner = IITChatModel(config)
    except CIIError as exc:  # unreadable CA bundle: report, do not start half-configured
        _log.error("IIT chat adapter not available code=%s", exc.code.value)
        return None
    return QueuedChatModel(
        inner,
        identity=gate_identity(config.base_url, config.api_key),
        policy=QueuePolicy(
            max_retries=settings.iit_chat_max_retries,
            queue_wait_s=float(settings.iit_chat_queue_wait_seconds),
            requests_per_minute=settings.iit_chat_requests_per_minute,
        ),
    )


def build_embedder(settings: Settings) -> BatchingEmbedder | None:
    if settings.missing_iit_embedding_requirements():
        return None
    config = IITEmbeddingConfig.from_settings(settings)
    try:
        model = IITEmbeddingModel(config)
    except CIIError as exc:
        _log.error("IIT embedding adapter not available code=%s", exc.code.value)
        return None
    return BatchingEmbedder(
        model,
        dimension=config.dimensions,
        request_timeout_s=float(settings.iit_embedding_timeout_seconds),
    )


def build_token_counter(settings: Settings) -> TokenCounter | None:
    """The pinned BGE tokenizer, or ``None`` (dense-unit planning then reports it unavailable)."""
    if not settings.bge_tokenizer_path or not settings.bge_tokenizer_sha256:
        return None
    try:
        return PinnedTokenizer.load(
            settings.bge_tokenizer_path,
            expected_sha256=settings.bge_tokenizer_sha256,
            revision=KNOWN_REVISIONS.get(settings.bge_tokenizer_sha256, "unrecorded"),
        )
    except TokenizerUnavailable as exc:
        _log.error("pinned tokenizer not available reason=%s", exc.reason)
        return None


def build_object_store(settings: Settings) -> tuple[ObjectStore, StorageTarget] | None:
    if settings.missing_object_store_requirements():
        return None
    if settings.object_store_provider == "local":
        assert settings.object_store_local_root is not None
        local = LocalObjectStore(Path(settings.object_store_local_root))
        return local, StorageTarget(provider="local", bucket="cii-artifacts")
    assert settings.object_store_endpoint_url is not None
    assert settings.object_store_region is not None
    assert settings.object_store_bucket is not None
    assert settings.object_store_access_key_id is not None
    assert settings.object_store_secret_access_key is not None
    store = S3ObjectStore(
        S3ObjectStoreConfig(
            endpoint_url=settings.object_store_endpoint_url,
            region=settings.object_store_region,
            bucket=settings.object_store_bucket,
            access_key_id=settings.object_store_access_key_id,
            secret_access_key=settings.object_store_secret_access_key,
            timeout_s=float(settings.object_store_timeout_seconds),
        )
    )
    return store, StorageTarget(provider="s3", bucket=settings.object_store_bucket)


__all__ = [
    "StorageTarget",
    "build_chat_model",
    "build_database",
    "build_embedder",
    "build_object_store",
    "build_token_counter",
]
