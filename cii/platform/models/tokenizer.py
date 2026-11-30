"""Pinned tokenizer for offline model-token counting (ADR-0017 D-02; AMB-08 D06 items 1-2).

Why this exists. The embedding service documents a limit of 512 model tokens per input and the
owner decided that CII must (a) pin the exact tokenizer artifact of ``BAAI/bge-small-en-v1.5``
and record its hash, (b) measure serialized inputs offline with that tokenizer, and (c) never
rely on provider-side truncation. A character-based estimate is not a model-token count, so the
dense-unit planner takes a ``TokenCounter`` and this module provides the pinned implementation.

What is pinned. The tokenizer is identified by the SHA-256 of its ``tokenizer.json`` bytes. The
file is read once, hashed, compared with the expected digest and only then parsed from the same
bytes, so the object that counts tokens is exactly the artifact whose hash was checked. Nothing
is downloaded: ``Tokenizer.from_pretrained`` is never called and no network access is needed.
Truncation and padding stored in the file are switched off explicitly, because a tokenizer that
truncates would report a count at the cap for an over-limit input and hide the overflow.

Pinned artifact (D06 benchmark, 2026-11-30; ADR-0019 §2): SHA-256
``d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66`` = Hugging Face revision
``5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`` (``KNOWN_REVISIONS``). Without
``CII_BGE_TOKENIZER_PATH`` and ``CII_BGE_TOKENIZER_SHA256`` no pinned tokenizer exists and the
planner reports ``tokenizer_unavailable``. The token budget (480) is configured separately.

The ``tokenizers`` runtime is an optional dependency (extra ``tokenizer``).
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

MODEL_NAME = "BAAI/bge-small-en-v1.5"
# Hugging Face revisions of verified tokenizer artifacts, keyed by the artifact's SHA-256. The file
# committed at config/models/bge-small-en-v1.5/tokenizer.json is byte-identical to the file at
# revision 5c38ec7c405ec4b44b94cc5a9bb96e735b38267a (verified 2026-11-29; D06 benchmark record). The
# revision is derived from the verified hash, so it cannot be configured inconsistently.
KNOWN_REVISIONS: dict[str, str] = {
    "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66": "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a",
}
SERVICE_MAX_MODEL_TOKENS = 512  # documented service limit per input; never the application budget
_MAX_TOKENIZER_FILE_BYTES = 32 * 1024 * 1024
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_REVISION = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class TokenizerUnavailable(RuntimeError):
    """The pinned tokenizer cannot be used; ``reason`` is a stable slug, never a path."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


@runtime_checkable
class TokenCounter(Protocol):
    """Counts model tokens of a final serialized input, special tokens included."""

    @property
    def tokenizer_id(self) -> str: ...

    def count(self, text: str) -> int: ...


class PinnedTokenizer:
    """``TokenCounter`` backed by a hash-verified ``tokenizer.json``."""

    def __init__(self, tokenizer: Any, *, tokenizer_id: str, sha256: str) -> None:
        self._tokenizer = tokenizer
        self._tokenizer_id = tokenizer_id
        self._sha256 = sha256

    def __repr__(self) -> str:
        return f"PinnedTokenizer(tokenizer_id={self._tokenizer_id!r})"

    @classmethod
    def load(
        cls,
        path: str | Path,
        *,
        expected_sha256: str,
        revision: str = "unrecorded",
        model_name: str = MODEL_NAME,
    ) -> PinnedTokenizer:
        """Load ``tokenizer.json`` only if its SHA-256 equals ``expected_sha256``."""
        if not _SHA256.fullmatch(expected_sha256):
            raise TokenizerUnavailable(
                "invalid_expected_hash",
                "The expected tokenizer hash must be 64 lower-case hexadecimal characters.",
            )
        if not _REVISION.fullmatch(revision):
            raise TokenizerUnavailable(
                "invalid_revision", "The tokenizer revision label is not valid."
            )
        data: bytes | None = None
        try:
            file_path = Path(path)
            if file_path.stat().st_size <= _MAX_TOKENIZER_FILE_BYTES:
                data = file_path.read_bytes()
        except OSError:
            data = None
        if data is None:
            raise TokenizerUnavailable(
                "artifact_unreadable", "The pinned tokenizer file is missing, unreadable or too large."
            )
        actual = hashlib.sha256(data).hexdigest()
        if actual != expected_sha256:
            raise TokenizerUnavailable(
                "hash_mismatch", "The tokenizer file does not match the pinned SHA-256."
            )
        try:
            from tokenizers import Tokenizer
        except ImportError:
            raise TokenizerUnavailable(
                "runtime_missing",
                "The tokenizers runtime is not installed (install the 'tokenizer' extra).",
            ) from None
        tokenizer: Any = None
        try:
            tokenizer = Tokenizer.from_buffer(data)
        except Exception:  # noqa: BLE001 - the library raises a bare Exception for a bad file
            tokenizer = None
        if tokenizer is None:
            raise TokenizerUnavailable(
                "artifact_invalid", "The pinned tokenizer file could not be parsed."
            )
        # A truncating tokenizer would hide an over-limit input; padding would inflate counts.
        tokenizer.no_truncation()
        tokenizer.no_padding()
        return cls(
            tokenizer, tokenizer_id=f"{model_name}@{revision}#{actual}", sha256=actual
        )

    @property
    def tokenizer_id(self) -> str:
        """``{model}@{revision}#{sha256}``: recorded on dense-unit plans and index manifests."""
        return self._tokenizer_id

    @property
    def sha256(self) -> str:
        return self._sha256

    def count(self, text: str) -> int:
        """Number of model tokens for ``text`` as one input, including special tokens."""
        return len(self._tokenizer.encode(text, add_special_tokens=True).ids)

    def count_many(self, texts: list[str]) -> list[int]:
        encodings = self._tokenizer.encode_batch(texts, add_special_tokens=True)
        return [len(encoding.ids) for encoding in encodings]


__all__ = [
    "KNOWN_REVISIONS",
    "MODEL_NAME",
    "SERVICE_MAX_MODEL_TOKENS",
    "PinnedTokenizer",
    "TokenCounter",
    "TokenizerUnavailable",
]
