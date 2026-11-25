"""Chunking (H §2.1): configuration, strategies C1-C3 and chunk-set materialization."""

from __future__ import annotations

from cii.ingestion.chunking.chunk_set import (
    MaterializedChunk,
    chunk_producer_config_hash,
    chunk_set_bytes,
    materialize,
    parse_chunk_set,
)
from cii.ingestion.chunking.config import (
    DEFAULT_CHUNKING_CONFIG_PATH,
    load_chunking_config,
    parse_chunking_config,
)
from cii.ingestion.chunking.splitting import estimate_tokens
from cii.ingestion.chunking.strategies import (
    contextual_header,
    draft_chunks,
    hard_cap_tokens,
    issuer_names,
)

CHUNKER_PRODUCER_NAME = "cii.ingestion.chunker"

__all__ = [
    "CHUNKER_PRODUCER_NAME",
    "DEFAULT_CHUNKING_CONFIG_PATH",
    "MaterializedChunk",
    "chunk_producer_config_hash",
    "chunk_set_bytes",
    "contextual_header",
    "draft_chunks",
    "estimate_tokens",
    "hard_cap_tokens",
    "issuer_names",
    "load_chunking_config",
    "materialize",
    "parse_chunk_set",
    "parse_chunking_config",
]
