"""Object storage port result models (F §3 ``ObjectStore``).

``PutResult`` and ``ObjectMeta`` are referenced by F §3 but their fields are not defined there.
The fields below are the minimum needed by the put protocol of G §8 and the
``storage_location`` columns of E §3.4 (``object_key``, ``codec``, ``stored_byte_size``).
See docs/implementation/pr5-integration-persistence-foundation.md, AMB-04.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import Field, StringConstraints

from cii.contracts.base import ContractModel
from cii.contracts.enums import StorageCodec

# Mirrors the ``storage_location.object_key`` CHECK constraint of E §3.4 and the key rule of G §8.
ObjectKey = Annotated[
    str, StringConstraints(pattern=r"^blobs/sha256/[0-9a-f]{2}/[0-9a-f]{64}(\.gz)?$")
]


class PutResult(ContractModel):
    key: ObjectKey
    existed: bool  # True when an object with the same stored size already existed (no write)
    stored_byte_size: int = Field(ge=0)
    codec: StorageCodec


class ObjectMeta(ContractModel):
    key: ObjectKey
    stored_byte_size: int = Field(ge=0)
    content_type: str | None


__all__ = ["ObjectKey", "ObjectMeta", "PutResult"]
