"""``ObjectStore`` port (F §3) with the immutability rules of G §8.

Contract for every adapter (checked by ``tests/contract/test_object_store_conformance.py``):

* ``put`` accepts only content-addressed keys (``keys.validate_object_key``) whose suffix
  matches the codec, and ``src`` holds the stored bytes (already gzip-compressed for the gzip
  codec, G §8 step 2).
* ``put`` never overwrites. If the key exists with the same stored size it is a no-op returning
  ``existed=True``; if it exists with a different size it raises ``StorageError``
  ``STORE_HASH_MISMATCH`` (G §8 step 2).
* ``get`` returns the stored bytes and raises ``STORE_NOT_FOUND`` for a missing key.
* ``head`` returns ``None`` for a missing key.
* ``delete`` exists for the retention and purge processes of E §7 only.
* Every failure is a ``StorageError`` with a conventions §3.7 ``STORE_*`` code.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import BinaryIO, Protocol, runtime_checkable

from cii.contracts.enums import StorageCodec
from cii.contracts.storage import ObjectMeta, PutResult


@runtime_checkable
class ObjectStore(Protocol):
    def put(self, key: str, src: BinaryIO, *, content_type: str, codec: StorageCodec) -> PutResult:
        ...

    def get(self, key: str) -> BinaryIO: ...

    def head(self, key: str) -> ObjectMeta | None: ...

    def delete(self, key: str) -> None: ...

    def iter_keys(self, prefix: str) -> Iterator[str]: ...


__all__ = ["ObjectStore"]
