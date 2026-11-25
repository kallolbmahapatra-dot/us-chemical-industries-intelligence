"""Storage codecs and the adapter-independent half of the put protocol (G §8; ADR-0017 D-07).

Shared by ``s3.py`` and ``local.py`` so that both adapters verify content, bound sizes and check
their arguments in exactly the same way.

Identity
    The identity of an object is the SHA-256 of its *original, uncompressed* bytes. gzip is a
    storage codec only: it changes the stored bytes and the ``.gz`` key suffix, never the digest.

Codec selection (G §8)
    gzip (mtime 0, level 6) for ``text/*``, JSON, JSONL, XML and HTML; identity otherwise.

Deterministic gzip
    ``gzip_deterministic`` writes the 10-byte member header itself (no file name, mtime 0, OS byte
    255 "unknown") instead of calling ``gzip.compress(..., mtime=0)``: on Python 3.11 and 3.12
    that call delegates the header to zlib, whose OS byte depends on the platform. The deflate
    stream is still produced by the linked zlib, so the stored bytes are identical for identical
    input on the same zlib build; a different zlib implementation may legally produce a different
    (equally valid) stream. Nothing depends on that, because the digest is over the original bytes.

Bounded decompression
    Every decompression here is incremental and stops at a caller-supplied limit, so a small
    hostile object cannot expand without bound. Exactly one gzip member is accepted; trailing
    data, a truncated stream or a second member is treated as corruption.

Errors are ``StorageError`` with a fixed message and ``details`` limited to ``component``,
``provider`` (when the caller names one) and ``failure``; they are raised outside ``except``
blocks so no library exception is chained to them.
"""

from __future__ import annotations

import hashlib
import re
import struct
import zlib
from collections.abc import Iterator
from typing import BinaryIO

from cii.contracts.base import JsonScalar
from cii.contracts.enums import ErrorCode, StorageCodec
from cii.contracts.errors import StorageError
from cii.platform.objectstore.keys import InvalidObjectKey, digest_of_key, validate_object_key

GZIP_LEVEL = 6
DEFAULT_MAX_DECOMPRESSED_BYTES = 1024 * 1024 * 1024
# ID1 ID2, CM=deflate, FLG=0 (no name, comment, extra or header CRC), MTIME=0, XFL=0, OS=255.
_GZIP_HEADER = b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\xff"
_INFLATE_CHUNK = 64 * 1024
_READ_CHUNK = 1024 * 1024
_MAX_CONTENT_TYPE_LENGTH = 255
_MEDIA_TOKEN = r"[A-Za-z0-9][A-Za-z0-9!#$&^_.+-]{0,126}"
_MEDIA_TYPE = re.compile(f"{_MEDIA_TOKEN}/{_MEDIA_TOKEN}")
KEY_NAMESPACE = "blobs/sha256/"
# What may follow the namespace at the start of a well-formed key: "ab", "ab/0123", "ab/<64>.gz".
_KEY_REMAINDER_PREFIX = re.compile(
    r"[0-9a-f]{0,2}|[0-9a-f]{2}/[0-9a-f]{0,64}|[0-9a-f]{2}/[0-9a-f]{64}\.(?:gz?)?"
)
_GZIP_CONTENT_TYPES = frozenset(
    {
        "application/json",
        "application/jsonl",
        "application/jsonlines",
        "application/x-jsonlines",
        "application/x-ndjson",
        "application/ndjson",
        "application/xml",
        "application/xhtml+xml",
    }
)


class _CorruptGzip(Exception):
    pass


class _ExpansionLimit(Exception):
    pass


def storage_failure(
    code: ErrorCode,
    *,
    failure: str,
    message: str,
    retryable: bool = False,
    provider: str | None = None,
    http_status: int | None = None,
) -> StorageError:
    """Build a ``StorageError`` whose details are a fixed, secret-free set of slugs."""
    details: dict[str, JsonScalar] = {"component": "object_store"}
    if provider is not None:
        details["provider"] = provider
    details["failure"] = failure
    if http_status is not None:
        details["http_status"] = http_status
    return StorageError(code, retryable=retryable, user_message=message, details=details)


def gzip_deterministic(data: bytes) -> bytes:
    """One gzip member: level 6, mtime 0, no file name, OS byte 255 (G §8)."""
    deflater = zlib.compressobj(GZIP_LEVEL, zlib.DEFLATED, -zlib.MAX_WBITS)
    body = deflater.compress(data) + deflater.flush()
    trailer = struct.pack("<II", zlib.crc32(data) & 0xFFFFFFFF, len(data) & 0xFFFFFFFF)
    return _GZIP_HEADER + body + trailer


def codec_for_content_type(content_type: str | None) -> StorageCodec:
    """G §8: gzip for ``text/*``, JSON, JSONL, XML and HTML; identity for everything else."""
    if not content_type:
        return StorageCodec.identity
    media_type = content_type.split(";", 1)[0].strip().lower()
    if (
        media_type.startswith("text/")
        or media_type in _GZIP_CONTENT_TYPES
        or media_type.endswith(("+json", "+xml"))
    ):
        return StorageCodec.gzip
    return StorageCodec.identity


def encode_for_storage(original: bytes, codec: StorageCodec) -> bytes:
    """Original bytes to stored bytes."""
    if codec is StorageCodec.gzip:
        return gzip_deterministic(original)
    return bytes(original)


def _inflate(stored: bytes, limit: int) -> Iterator[bytes]:
    """Yield the decompressed chunks of exactly one gzip member, at most ``limit`` bytes."""
    inflater = zlib.decompressobj(wbits=zlib.MAX_WBITS | 16)  # gzip container only
    pending = stored
    total = 0
    while True:
        corrupt = False
        chunk = b""
        try:
            chunk = inflater.decompress(pending, _INFLATE_CHUNK)
        except zlib.error:
            corrupt = True
        if corrupt:
            raise _CorruptGzip
        total += len(chunk)
        if total > limit:
            raise _ExpansionLimit
        if chunk:
            yield chunk
        if inflater.eof:
            break
        pending = inflater.unconsumed_tail
        if not pending and not chunk:
            raise _CorruptGzip  # input exhausted before the end of the member
    if inflater.unused_data:
        raise _CorruptGzip  # trailing bytes or a second member


def _invalid_gzip(provider: str | None) -> StorageError:
    return storage_failure(
        ErrorCode.STORE_HASH_MISMATCH,
        failure="invalid_gzip",
        message="The stored object does not match its content address.",
        provider=provider,
    )


def _too_large(code: ErrorCode, provider: str | None) -> StorageError:
    return storage_failure(
        code,
        failure="decompressed_too_large",
        message="The object expands beyond the configured size limit.",
        provider=provider,
    )


def _check_limit(limit: int) -> None:
    if limit <= 0:
        raise ValueError("the size limit must be positive")


def decode_from_storage(
    stored: bytes,
    codec: StorageCodec,
    *,
    max_decompressed_bytes: int = DEFAULT_MAX_DECOMPRESSED_BYTES,
    provider: str | None = None,
) -> bytes:
    """Stored bytes to original bytes.

    Raises ``STORE_HASH_MISMATCH`` for corrupt gzip and ``STORE_READ_FAILED`` when the original
    would exceed ``max_decompressed_bytes``.
    """
    _check_limit(max_decompressed_bytes)
    if codec is not StorageCodec.gzip:
        if len(stored) > max_decompressed_bytes:
            raise _too_large(ErrorCode.STORE_READ_FAILED, provider)
        return bytes(stored)
    outcome = "ok"
    chunks: list[bytes] = []
    try:
        chunks.extend(_inflate(stored, max_decompressed_bytes))
    except _CorruptGzip:
        outcome = "corrupt"
    except _ExpansionLimit:
        outcome = "too_large"
    if outcome == "corrupt":
        raise _invalid_gzip(provider)
    if outcome == "too_large":
        raise _too_large(ErrorCode.STORE_READ_FAILED, provider)
    return b"".join(chunks)


def _original_digest(stored: bytes, codec: StorageCodec, limit: int) -> str:
    digest = hashlib.sha256()
    if codec is StorageCodec.gzip:
        for chunk in _inflate(stored, limit):
            digest.update(chunk)
    else:
        if len(stored) > limit:
            raise _ExpansionLimit
        digest.update(stored)
    return digest.hexdigest()


def original_sha256(
    stored: bytes,
    codec: StorageCodec,
    *,
    max_original_bytes: int = DEFAULT_MAX_DECOMPRESSED_BYTES,
    provider: str | None = None,
) -> str:
    """SHA-256 of the original bytes behind ``stored``, without materializing them.

    Same errors as ``decode_from_storage``.
    """
    _check_limit(max_original_bytes)
    outcome = "ok"
    digest = ""
    try:
        digest = _original_digest(stored, codec, max_original_bytes)
    except _CorruptGzip:
        outcome = "corrupt"
    except _ExpansionLimit:
        outcome = "too_large"
    if outcome == "corrupt":
        raise _invalid_gzip(provider)
    if outcome == "too_large":
        raise _too_large(ErrorCode.STORE_READ_FAILED, provider)
    return digest


def verify_content_address(
    key: str,
    stored: bytes,
    codec: StorageCodec,
    *,
    max_original_bytes: int = DEFAULT_MAX_DECOMPRESSED_BYTES,
    provider: str | None = None,
) -> None:
    """Put-side check (G §8 step 2): ``stored`` must decode to the bytes the key was derived from.

    Raises ``STORE_WRITE_FAILED`` for a key that is not a content address for ``codec`` or for an
    original larger than ``max_original_bytes`` (it cannot be verified, so it is not written), and
    ``STORE_HASH_MISMATCH`` for corrupt gzip or a digest that differs from the key.
    """
    _check_limit(max_original_bytes)
    require_valid_key(key, ErrorCode.STORE_WRITE_FAILED, codec, provider=provider)
    outcome = "ok"
    digest = ""
    try:
        digest = _original_digest(stored, codec, max_original_bytes)
    except _CorruptGzip:
        outcome = "corrupt"
    except _ExpansionLimit:
        outcome = "too_large"
    if outcome == "corrupt":
        raise _invalid_gzip(provider)
    if outcome == "too_large":
        raise _too_large(ErrorCode.STORE_WRITE_FAILED, provider)
    if digest != digest_of_key(key):
        raise storage_failure(
            ErrorCode.STORE_HASH_MISMATCH,
            failure="content_hash_mismatch",
            message="The stored object does not match its content address.",
            provider=provider,
        )


def require_valid_key(
    key: str,
    code: ErrorCode,
    codec: StorageCodec | None = None,
    *,
    provider: str | None = None,
) -> str:
    """``validate_object_key`` as a ``StorageError`` with the caller's ``STORE_*`` code."""
    valid = True
    try:
        validate_object_key(key, codec)
    except InvalidObjectKey:
        valid = False
    if not valid:
        raise storage_failure(
            code,
            failure="invalid_key",
            message="The object key is not a valid content address.",
            provider=provider,
        )
    return key


def require_listing_prefix(prefix: str, *, provider: str | None = None) -> str:
    """Return the prefix an adapter may list for ``iter_keys(prefix)``.

    Only the content-address namespace is ever listed. A prefix that is itself a prefix of
    ``blobs/sha256/`` (``""``, ``"blobs/"``) is widened to exactly that namespace; a longer prefix
    must be the beginning of a well-formed key. Anything else raises ``STORE_READ_FAILED``.
    """
    if isinstance(prefix, str):
        if KEY_NAMESPACE.startswith(prefix):
            return KEY_NAMESPACE
        if prefix.startswith(KEY_NAMESPACE) and _KEY_REMAINDER_PREFIX.fullmatch(
            prefix[len(KEY_NAMESPACE) :]
        ):
            return prefix
    raise storage_failure(
        ErrorCode.STORE_READ_FAILED,
        failure="invalid_prefix",
        message="The listing prefix is outside the content-address namespace.",
        provider=provider,
    )


def is_content_address(key: str) -> bool:
    try:
        validate_object_key(key)
    except InvalidObjectKey:
        return False
    return True


def require_content_type(content_type: str, *, provider: str | None = None) -> str:
    """Accept only a plain media type (optionally with parameters) that is safe as a header.

    The value is stored with the object and sent as ``Content-Type``; control characters, non-ASCII
    text or irregular spacing would either break the request or change under canonicalization.
    """
    valid = (
        isinstance(content_type, str)
        and len(content_type) <= _MAX_CONTENT_TYPE_LENGTH
        and all(" " <= character <= "~" for character in content_type)
        and content_type == " ".join(content_type.split())
        and _MEDIA_TYPE.fullmatch(content_type.split(";", 1)[0].strip()) is not None
    )
    if not valid:
        raise storage_failure(
            ErrorCode.STORE_WRITE_FAILED,
            failure="invalid_content_type",
            message="The object content type is not a valid media type.",
            provider=provider,
        )
    return content_type


def read_stored_bytes(src: BinaryIO, *, max_bytes: int, provider: str | None = None) -> bytes:
    """Read ``put``'s source fully, refusing more than ``max_bytes`` (``STORE_WRITE_FAILED``)."""
    _check_limit(max_bytes)
    chunks: list[bytes] = []
    total = 0
    unreadable = False
    try:
        while total <= max_bytes:
            chunk = src.read(min(_READ_CHUNK, max_bytes + 1 - total))
            if not isinstance(chunk, bytes | bytearray | memoryview):
                unreadable = True
                break
            if not chunk:
                break
            chunks.append(bytes(chunk))
            total += len(chunk)
    except Exception:  # noqa: BLE001 - F §6 rule 1: any stream failure becomes a StorageError
        unreadable = True
    if unreadable:
        raise storage_failure(
            ErrorCode.STORE_WRITE_FAILED,
            failure="source_unreadable",
            message="The object source could not be read as bytes.",
            provider=provider,
        )
    if total > max_bytes:
        raise storage_failure(
            ErrorCode.STORE_WRITE_FAILED,
            failure="object_too_large",
            message="The object is larger than the configured size limit.",
            provider=provider,
        )
    return b"".join(chunks)


__all__ = [
    "DEFAULT_MAX_DECOMPRESSED_BYTES",
    "GZIP_LEVEL",
    "KEY_NAMESPACE",
    "codec_for_content_type",
    "decode_from_storage",
    "encode_for_storage",
    "gzip_deterministic",
    "is_content_address",
    "original_sha256",
    "read_stored_bytes",
    "require_content_type",
    "require_listing_prefix",
    "require_valid_key",
    "storage_failure",
    "verify_content_address",
]
