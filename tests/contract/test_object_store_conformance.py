"""ObjectStore port conformance (F §3; G §8 immutability). Every future adapter must pass this.

Only the in-memory fake exists in PR #5 (D-34 is open). S3/local adapters join ``FACTORIES``
when they are implemented; they must never be exercised against a real bucket in unit tests.
"""

from __future__ import annotations

import gzip
import hashlib
import io
from collections.abc import Callable

import pytest

from cii.contracts.enums import ErrorCode, StorageCodec
from cii.contracts.errors import StorageError
from cii.platform.objectstore.base import ObjectStore
from cii.platform.objectstore.keys import content_address_key
from tests.fakes.objectstore import InMemoryObjectStore

FACTORIES: list[tuple[str, Callable[[], ObjectStore]]] = [("in_memory", InMemoryObjectStore)]

ORIGINAL = b"<html>synthetic filing text, not SEC data</html>"
SHA = hashlib.sha256(ORIGINAL).hexdigest()
GZ_BYTES = gzip.compress(ORIGINAL, mtime=0)
GZ_KEY = content_address_key(SHA, StorageCodec.gzip)
ID_KEY = content_address_key(SHA, StorageCodec.identity)


@pytest.fixture(params=FACTORIES, ids=[name for name, _ in FACTORIES])
def store(request: pytest.FixtureRequest) -> ObjectStore:
    return request.param[1]()


def _put(store: ObjectStore, key: str, data: bytes, codec: StorageCodec):
    return store.put(key, io.BytesIO(data), content_type="text/html", codec=codec)


def test_satisfies_the_port(store: ObjectStore) -> None:
    assert isinstance(store, ObjectStore)


def test_put_head_get_round_trip_returns_stored_bytes(store: ObjectStore) -> None:
    result = _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
    assert (result.key, result.existed, result.stored_byte_size, result.codec) == (
        GZ_KEY, False, len(GZ_BYTES), StorageCodec.gzip,
    )
    meta = store.head(GZ_KEY)
    assert meta is not None and meta.stored_byte_size == len(GZ_BYTES)
    assert meta.content_type == "text/html"
    assert gzip.decompress(store.get(GZ_KEY).read()) == ORIGINAL


def test_put_is_idempotent_and_never_overwrites(store: ObjectStore) -> None:
    _put(store, ID_KEY, ORIGINAL, StorageCodec.identity)
    again = _put(store, ID_KEY, ORIGINAL, StorageCodec.identity)
    assert again.existed is True
    with pytest.raises(StorageError) as caught:
        _put(store, ID_KEY, ORIGINAL + b"tampered", StorageCodec.identity)
    assert caught.value.code is ErrorCode.STORE_HASH_MISMATCH
    assert caught.value.retryable is False
    assert store.get(ID_KEY).read() == ORIGINAL


@pytest.mark.parametrize(
    ("key", "codec"),
    [
        (ID_KEY, StorageCodec.gzip),
        (GZ_KEY, StorageCodec.identity),
        ("raw/0000029915/0001193125-15-118890/doc.htm", StorageCodec.identity),
        (f"blobs/sha256/zz/{SHA}", StorageCodec.identity),
        (f"../blobs/sha256/{SHA[:2]}/{SHA}", StorageCodec.identity),
    ],
)
def test_only_content_addressed_keys_matching_the_codec_are_writable(
    store: ObjectStore, key: str, codec: StorageCodec
) -> None:
    with pytest.raises(StorageError) as caught:
        _put(store, key, ORIGINAL, codec)
    assert caught.value.code is ErrorCode.STORE_WRITE_FAILED
    assert list(store.iter_keys("")) == []


def test_missing_objects(store: ObjectStore) -> None:
    assert store.head(ID_KEY) is None
    with pytest.raises(StorageError) as caught:
        store.get(ID_KEY)
    assert caught.value.code is ErrorCode.STORE_NOT_FOUND


def test_iter_keys_filters_by_prefix_in_stable_order(store: ObjectStore) -> None:
    other = hashlib.sha256(b"other synthetic bytes").hexdigest()
    other_key = content_address_key(other, StorageCodec.identity)
    _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
    _put(store, ID_KEY, ORIGINAL, StorageCodec.identity)
    _put(store, other_key, b"other synthetic bytes", StorageCodec.identity)
    assert list(store.iter_keys(f"blobs/sha256/{SHA[:2]}/")) == sorted([GZ_KEY, ID_KEY])
    assert sorted(store.iter_keys("blobs/")) == sorted([GZ_KEY, ID_KEY, other_key])


def test_delete_removes_only_the_named_object(store: ObjectStore) -> None:
    _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
    _put(store, ID_KEY, ORIGINAL, StorageCodec.identity)
    store.delete(ID_KEY)
    assert store.head(ID_KEY) is None
    assert store.head(GZ_KEY) is not None
