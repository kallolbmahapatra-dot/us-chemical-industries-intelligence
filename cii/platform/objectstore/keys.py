"""Content-addressed object keys (ADR-0005 decision 5; G §8; E §3.4 ``object_key`` CHECK).

``blobs/sha256/{sha[0:2]}/{sha}`` plus ``.gz`` for the gzip codec, where ``sha`` is the SHA-256
of the original, uncompressed bytes. Keys are a pure function of the content, so a key can never
be reused for different content and an existing object is never overwritten.

M places key derivation in ``cii.registry.storage_keys`` (REG-U-01). The registry module does not
exist yet; the rule lives here, next to the port that enforces it, until it does.
"""

from __future__ import annotations

import re

from cii.contracts.enums import StorageCodec

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_OBJECT_KEY = re.compile(r"^blobs/sha256/([0-9a-f]{2})/([0-9a-f]{64})(\.gz)?$")


class InvalidObjectKey(ValueError):
    """Raised for a key that violates the content-addressing rule."""


def content_address_key(sha256_hex: str, codec: StorageCodec) -> str:
    if not _SHA256.fullmatch(sha256_hex):
        raise InvalidObjectKey("sha256 must be 64 lowercase hexadecimal characters")
    suffix = ".gz" if codec is StorageCodec.gzip else ""
    return f"blobs/sha256/{sha256_hex[:2]}/{sha256_hex}{suffix}"


def validate_object_key(key: str, codec: StorageCodec | None = None) -> str:
    """Return ``key`` if it is a well-formed content address (and matches ``codec`` if given)."""
    match = _OBJECT_KEY.fullmatch(key)
    if match is None:
        raise InvalidObjectKey("object key is not a content address under blobs/sha256/")
    prefix, digest, gz = match.groups()
    if digest[:2] != prefix:
        raise InvalidObjectKey("object key prefix does not match the digest")
    if codec is not None and (gz is not None) != (codec is StorageCodec.gzip):
        raise InvalidObjectKey("object key suffix does not match the storage codec")
    return key


def digest_of_key(key: str) -> str:
    validate_object_key(key)
    return key.split("/")[3][:64]


__all__ = ["InvalidObjectKey", "content_address_key", "digest_of_key", "validate_object_key"]
