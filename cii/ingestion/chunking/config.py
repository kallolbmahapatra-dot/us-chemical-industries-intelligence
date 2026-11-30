"""Loader of the chunking strategies (``config/chunking.v1.0.yaml``; H §2.1, ADR-0010).

The file is parsed with ``yaml.safe_load`` and validated strictly: only the deterministic
estimate ``ceil(chars / 4)`` is supported, chunker ids follow the ``chunker_config`` CHECK
(``^[a-z0-9_]+$``), strategies are ``ChunkStrategy`` values, the header template uses only the
H §2.1 placeholders. A malformed file raises ``ValueError``/``TypeError`` (a start-up error, never a runtime
fallback).
"""

from __future__ import annotations

import re
import string
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import yaml

from cii.contracts.enums import ChunkStrategy
from cii.ingestion.models import ChunkerConfig, ChunkingConfig

DEFAULT_CHUNKING_CONFIG_PATH = Path(__file__).resolve().parents[3] / "config" / "chunking.v1.0.yaml"
SUPPORTED_TOKEN_ESTIMATE = "ceil(chars / 4)"
HEADER_PLACEHOLDERS = frozenset(
    {"issuer_names", "form", "report_date", "filing_date", "section_title"}
)
_CHUNKER_ID = re.compile(r"^[a-z0-9_]+$")
_MAX_CONFIG_BYTES = 1_048_576


def load_chunking_config(path: Path | str = DEFAULT_CHUNKING_CONFIG_PATH) -> ChunkingConfig:
    data = Path(path).read_bytes()
    if len(data) > _MAX_CONFIG_BYTES:
        raise ValueError("the chunking configuration file is too large")
    return parse_chunking_config(yaml.safe_load(data.decode("utf-8")))


def parse_chunking_config(raw: Any) -> ChunkingConfig:
    if not isinstance(raw, dict):
        raise TypeError("the chunking configuration must be a mapping")
    version = _text(raw, "version")
    estimate = _text(raw, "token_estimate")
    if estimate != SUPPORTED_TOKEN_ESTIMATE:
        raise ValueError("only the token estimate 'ceil(chars / 4)' is supported")
    template = _text(raw, "contextual_header_template")
    names = {name for _, name, _, _ in string.Formatter().parse(template) if name is not None}
    if not names <= HEADER_PLACEHOLDERS:
        raise ValueError("the contextual header template uses an unknown placeholder")
    factor = _decimal(raw.get("embedding_input_cap_factor"))
    chunkers_raw = raw.get("chunkers")
    if not isinstance(chunkers_raw, list) or not chunkers_raw:
        raise ValueError("the chunking configuration needs a non-empty chunkers list")
    chunkers: dict[str, ChunkerConfig] = {}
    for entry in chunkers_raw:
        if not isinstance(entry, dict):
            raise TypeError("every chunker entry must be a mapping")
        chunker_id = _text(entry, "chunker_id")
        if not _CHUNKER_ID.fullmatch(chunker_id) or chunker_id in chunkers:
            raise ValueError("chunker ids must be unique and match ^[a-z0-9_]+$")
        params = entry.get("params")
        if not isinstance(params, dict):
            raise TypeError("chunker params must be a mapping")
        config = ChunkerConfig(
            chunker_id=chunker_id,
            strategy=ChunkStrategy(_text(entry, "strategy")),
            version=_text(entry, "version"),
            params=dict(params),
            token_estimate=estimate,
            contextual_header_template=template,
            embedding_input_cap_factor=factor,
            config_version=version,
        )
        config.int_param("target_tokens")
        config.int_param("overlap_tokens")
        if config.int_param("target_tokens") < 1:
            raise ValueError("target_tokens must be positive")
        chunkers[chunker_id] = config
    return ChunkingConfig(version=version, chunkers=chunkers)


def _text(raw: dict[str, Any], key: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"the chunking configuration needs a text value for {key}")
    return value


def _decimal(value: Any) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        raise TypeError("embedding_input_cap_factor must be a number")
    result: Decimal | None = None
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        result = None
    if result is None or not (Decimal(0) < result <= Decimal(1)):
        raise ValueError("embedding_input_cap_factor must be in (0, 1]")
    return result


__all__ = [
    "DEFAULT_CHUNKING_CONFIG_PATH",
    "HEADER_PLACEHOLDERS",
    "SUPPORTED_TOKEN_ESTIMATE",
    "load_chunking_config",
    "parse_chunking_config",
]
