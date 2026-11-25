"""ObjectStore port conformance (F §3; G §8 immutability). Every adapter must pass this.

The same rules run against the in-memory reference, ``LocalObjectStore`` on a temporary directory
and ``S3ObjectStore`` (Supabase Storage through its S3-compatible API, ADR-0017 D-07) against the
offline, SigV4-verifying S3 double in ``tests/fakes/s3_http.py``. No adapter is ever exercised
against a real bucket.
"""

from __future__ import annotations

import gzip
import hashlib
import io
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path

import pytest

from cii.contracts.enums import ErrorCode, StorageCodec
from cii.contracts.errors import StorageError
from cii.platform.objectstore.base import ObjectStore
from cii.platform.objectstore.keys import content_address_key
from cii.platform.objectstore.local import LocalObjectStore
from cii.platform.objectstore.s3 import S3ObjectStore
from tests.fakes.objectstore import InMemoryObjectStore
from tests.fakes.s3_http import FakeS3Service, fixed_clock, s3_config


@contextmanager
def _in_memory(_tmp_path: Path) -> Iterator[ObjectStore]:
    yield InMemoryObjectStore()


@contextmanager
def _local(tmp_path: Path) -> Iterator[ObjectStore]:
    yield LocalObjectStore(tmp_path / "artifacts")


@contextmanager
def _s3(_tmp_path: Path) -> Iterator[ObjectStore]:
    service = FakeS3Service(page_size=2)  # small pages: listings paginate
    with S3ObjectStore(s3_config(), transport=service.transport(), clock=fixed_clock) as store:
        yield store
    # What only the service can observe: every request was correctly signed, no PUT was
    # unconditional, nothing was overwritten and no bucket-level call was attempted.
    assert service.rejected_signatures == 0
    assert service.unconditional_puts == 0 and service.overwrites == 0
    assert service.unsupported_calls == []


FACTORIES: list[tuple[str, Callable[[Path], AbstractContextManager[ObjectStore]]]] = [
    ("in_memory", _in_memory),
    ("local", _local),
    ("s3", _s3),
]

ORIGINAL = b"<html>synthetic filing text, not SEC data</html>"
SHA = hashlib.sha256(ORIGINAL).hexdigest()
GZ_BYTES = gzip.compress(ORIGINAL, mtime=0)
GZ_KEY = content_address_key(SHA, StorageCodec.gzip)
ID_KEY = content_address_key(SHA, StorageCodec.identity)


@pytest.fixture(params=FACTORIES, ids=[name for name, _ in FACTORIES])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[ObjectStore]:
    with request.param[1](tmp_path) as adapter:
        yield adapter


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
