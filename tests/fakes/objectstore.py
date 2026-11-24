"""``InMemoryObjectStore``: in-memory ``ObjectStore`` with the immutability rules of G §8."""

from __future__ import annotations

import gzip
import hashlib
import io
import zlib
from collections.abc import Iterator
from typing import BinaryIO

from cii.contracts.enums import ErrorCode, StorageCodec
from cii.contracts.errors import StorageError
from cii.contracts.storage import ObjectMeta, PutResult
from cii.platform.objectstore.keys import InvalidObjectKey, digest_of_key, validate_object_key


def _invalid_key(code: ErrorCode) -> StorageError:
    return StorageError(
        code,
        retryable=False,
        user_message="The object key is not a valid content address.",
        details={"component": "object_store", "failure": "invalid_key"},
    )


class InMemoryObjectStore:
    def __init__(self) -> None:
        self._objects: dict[str, tuple[bytes, str, StorageCodec]] = {}
        self.write_count = 0

    def _check(self, key: str, code: ErrorCode, codec: StorageCodec | None = None) -> None:
        valid = True
        try:
            validate_object_key(key, codec)
        except InvalidObjectKey:
            valid = False
        if not valid:
            raise _invalid_key(code)

    def put(self, key: str, src: BinaryIO, *, content_type: str, codec: StorageCodec) -> PutResult:
        self._check(key, ErrorCode.STORE_WRITE_FAILED, codec)
        data = src.read()
        try:
            original = gzip.decompress(data) if codec is StorageCodec.gzip else data
        except (EOFError, OSError, zlib.error):
            raise StorageError(
                ErrorCode.STORE_HASH_MISMATCH,
                retryable=False,
                user_message="The stored object does not match its content address.",
                details={"component": "object_store", "failure": "invalid_gzip"},
            ) from None
        actual_digest = hashlib.sha256(original).hexdigest()
        if actual_digest != digest_of_key(key):
            raise StorageError(
                ErrorCode.STORE_HASH_MISMATCH,
                retryable=False,
                user_message="The stored object does not match its content address.",
                details={"component": "object_store", "failure": "content_hash_mismatch"},
            )
        existing = self._objects.get(key)
        if existing is not None:
            if len(existing[0]) != len(data):
                raise StorageError(
                    ErrorCode.STORE_HASH_MISMATCH,
                    retryable=False,
                    user_message="An object with this key exists with a different size.",
                    details={"component": "object_store", "failure": "size_mismatch"},
                )
            return PutResult(key=key, existed=True, stored_byte_size=len(data), codec=codec)
        self._objects[key] = (bytes(data), content_type, codec)
        self.write_count += 1
        return PutResult(key=key, existed=False, stored_byte_size=len(data), codec=codec)

    def get(self, key: str) -> BinaryIO:
        self._check(key, ErrorCode.STORE_READ_FAILED)
        existing = self._objects.get(key)
        if existing is None:
            raise StorageError(
                ErrorCode.STORE_NOT_FOUND,
                retryable=False,
                user_message="The requested object does not exist.",
                details={"component": "object_store", "failure": "not_found"},
            )
        return io.BytesIO(existing[0])

    def head(self, key: str) -> ObjectMeta | None:
        self._check(key, ErrorCode.STORE_READ_FAILED)
        existing = self._objects.get(key)
        if existing is None:
            return None
        return ObjectMeta(key=key, stored_byte_size=len(existing[0]), content_type=existing[1])

    def delete(self, key: str) -> None:
        self._check(key, ErrorCode.STORE_WRITE_FAILED)
        self._objects.pop(key, None)

    def iter_keys(self, prefix: str) -> Iterator[str]:
        return iter(sorted(key for key in self._objects if key.startswith(prefix)))
