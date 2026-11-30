"""``LocalObjectStore``: atomic exclusive create, hash verification, confinement, listing.

The shared port rules are also run through ``tests/contract/test_object_store_conformance.py``.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import os
from pathlib import Path

import pytest

from cii.config import ConfigurationError
from cii.contracts.enums import ErrorCode, StorageCodec
from cii.contracts.errors import StorageError
from cii.contracts.storage import PutResult
from cii.platform.objectstore import local
from cii.platform.objectstore.base import ObjectStore
from cii.platform.objectstore.codec import gzip_deterministic
from cii.platform.objectstore.keys import content_address_key
from cii.platform.objectstore.local import LocalObjectStore

ORIGINAL = b"<html>synthetic filing text, not SEC data</html>" * 20
SHA = hashlib.sha256(ORIGINAL).hexdigest()
GZ_BYTES = gzip_deterministic(ORIGINAL)
GZ_KEY = content_address_key(SHA, StorageCodec.gzip)
ID_KEY = content_address_key(SHA, StorageCodec.identity)
# The same original content in a different, equally valid gzip encoding (different stored size).
OTHER_GZ_BYTES = gzip.compress(ORIGINAL, 1, mtime=0)
assert len(OTHER_GZ_BYTES) != len(GZ_BYTES)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path / "artifacts"


@pytest.fixture
def store(root: Path) -> LocalObjectStore:
    return LocalObjectStore(root)


def _put(
    store: LocalObjectStore, key: str, data: bytes, codec: StorageCodec, **kwargs: str
) -> PutResult:
    content_type = kwargs.get("content_type", "text/html")
    return store.put(key, io.BytesIO(data), content_type=content_type, codec=codec)


def _files(root: Path) -> list[str]:
    return sorted(
        path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()
    )


def _assert_clean(error: StorageError, code: ErrorCode, failure: str, root: Path) -> None:
    assert (error.code, error.details["failure"]) == (code, failure)
    assert error.details == {"component": "object_store", "provider": "local", "failure": failure}
    assert error.__cause__ is None and error.__context__ is None
    assert str(root) not in f"{error} {error!r}"


# --- round trip and layout -----------------------------------------------------------------


def test_put_stores_the_bytes_at_root_slash_key_with_a_content_type_sidecar(
    store: LocalObjectStore, root: Path
) -> None:
    assert isinstance(store, ObjectStore)
    result = _put(
        store, GZ_KEY, GZ_BYTES, StorageCodec.gzip, content_type="text/html; charset=utf-8"
    )
    assert (result.key, result.existed, result.stored_byte_size, result.codec) == (
        GZ_KEY, False, len(GZ_BYTES), StorageCodec.gzip,
    )
    assert _files(root) == [GZ_KEY, GZ_KEY + ".meta.json"]  # no temporary file is left behind
    assert (root / GZ_KEY).read_bytes() == GZ_BYTES
    meta = store.head(GZ_KEY)
    assert meta is not None
    assert (meta.key, meta.stored_byte_size, meta.content_type) == (
        GZ_KEY, len(GZ_BYTES), "text/html; charset=utf-8",
    )
    assert gzip.decompress(store.get(GZ_KEY).read()) == ORIGINAL


def test_storage_uri_uses_the_volume_name_not_the_directory(root: Path) -> None:
    assert LocalObjectStore(root).storage_uri(GZ_KEY) == f"local://cii-artifacts/{GZ_KEY}"
    assert LocalObjectStore(root, "cii-dev-artifacts").storage_uri(ID_KEY) == (
        f"local://cii-dev-artifacts/{ID_KEY}"
    )
    with pytest.raises(StorageError):
        LocalObjectStore(root).storage_uri("../etc/passwd")


def test_repr_shows_the_volume_and_not_the_path(store: LocalObjectStore, root: Path) -> None:
    assert repr(store) == "LocalObjectStore(volume='cii-artifacts')"
    assert str(root) not in f"{store!r} {store}"


@pytest.mark.parametrize(
    "arguments",
    [{"volume": "UPPER"}, {"volume": "ab"}, {"volume": "a..b"}, {"volume": "../x"},
     {"volume": "-leading"}, {"max_object_bytes": 0}, {"max_object_bytes": True},
     {"max_original_bytes": -1}],
)
def test_constructor_rejects_invalid_values(root: Path, arguments: dict) -> None:
    with pytest.raises(ConfigurationError):
        LocalObjectStore(root, **arguments)


# --- hash verification before anything is written --------------------------------------------


@pytest.mark.parametrize(
    ("key", "data", "codec", "code", "failure"),
    [
        (ID_KEY, ORIGINAL + b"tampered", StorageCodec.identity,
         ErrorCode.STORE_HASH_MISMATCH, "content_hash_mismatch"),
        (GZ_KEY, gzip_deterministic(ORIGINAL + b"tampered"), StorageCodec.gzip,
         ErrorCode.STORE_HASH_MISMATCH, "content_hash_mismatch"),
        (GZ_KEY, ORIGINAL, StorageCodec.gzip, ErrorCode.STORE_HASH_MISMATCH, "invalid_gzip"),
        (GZ_KEY, GZ_BYTES[:-3], StorageCodec.gzip, ErrorCode.STORE_HASH_MISMATCH, "invalid_gzip"),
        (ID_KEY, GZ_BYTES, StorageCodec.identity,
         ErrorCode.STORE_HASH_MISMATCH, "content_hash_mismatch"),
        (ID_KEY, ORIGINAL, StorageCodec.gzip, ErrorCode.STORE_WRITE_FAILED, "invalid_key"),
        (f"../{ID_KEY}", ORIGINAL, StorageCodec.identity, ErrorCode.STORE_WRITE_FAILED,
         "invalid_key"),
        ("blobs/sha256/../../escape", ORIGINAL, StorageCodec.identity,
         ErrorCode.STORE_WRITE_FAILED, "invalid_key"),
    ],
)
def test_content_that_does_not_match_its_key_is_rejected_and_nothing_is_written(
    store: LocalObjectStore, root: Path, key: str, data: bytes, codec: StorageCodec,
    code: ErrorCode, failure: str,
) -> None:
    with pytest.raises(StorageError) as caught:
        _put(store, key, data, codec)
    _assert_clean(caught.value, code, failure, root)
    assert caught.value.retryable is False
    assert not root.exists()  # not even a directory was created
    assert list(store.iter_keys("")) == []


def test_an_invalid_content_type_is_rejected_before_writing(
    store: LocalObjectStore, root: Path
) -> None:
    with pytest.raises(StorageError) as caught:
        _put(store, ID_KEY, ORIGINAL, StorageCodec.identity, content_type="text/html\r\nx: y")
    _assert_clean(caught.value, ErrorCode.STORE_WRITE_FAILED, "invalid_content_type", root)
    assert not root.exists()


def test_a_gzip_bomb_is_rejected_before_writing(root: Path) -> None:
    zeros = bytes(8 * 1024 * 1024)
    key = content_address_key(hashlib.sha256(zeros).hexdigest(), StorageCodec.gzip)
    store = LocalObjectStore(root, max_original_bytes=1024 * 1024)
    with pytest.raises(StorageError) as caught:
        _put(store, key, gzip_deterministic(zeros), StorageCodec.gzip)
    _assert_clean(caught.value, ErrorCode.STORE_WRITE_FAILED, "decompressed_too_large", root)
    assert not root.exists()


# --- immutability --------------------------------------------------------------------------


def test_re_put_is_idempotent_and_does_not_rewrite_the_file(
    store: LocalObjectStore, root: Path
) -> None:
    _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
    before = os.stat(root / GZ_KEY)
    again = _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip, content_type="text/plain")
    after = os.stat(root / GZ_KEY)
    assert again.existed is True and again.stored_byte_size == len(GZ_BYTES)
    assert (after.st_ino, after.st_mtime_ns, after.st_size) == (
        before.st_ino, before.st_mtime_ns, before.st_size,
    )
    head = store.head(GZ_KEY)
    assert head is not None and head.content_type == "text/html"  # the first writer's metadata
    assert _files(root) == [GZ_KEY, GZ_KEY + ".meta.json"]


def test_an_existing_key_with_a_different_stored_size_is_a_hash_mismatch_and_is_kept(
    store: LocalObjectStore, root: Path
) -> None:
    _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
    with pytest.raises(StorageError) as caught:
        _put(store, GZ_KEY, OTHER_GZ_BYTES, StorageCodec.gzip)
    _assert_clean(caught.value, ErrorCode.STORE_HASH_MISMATCH, "size_mismatch", root)
    assert caught.value.retryable is False
    assert (root / GZ_KEY).read_bytes() == GZ_BYTES
    assert _files(root) == [GZ_KEY, GZ_KEY + ".meta.json"]


def _lose_the_race(monkeypatch: pytest.MonkeyPatch, winner_bytes: bytes) -> list[str]:
    """Make another writer publish the object just before this writer's atomic link."""
    real_link = os.link
    linked: list[str] = []

    def racing_link(source: str, target: Path) -> None:
        if not str(target).endswith(".meta.json"):
            Path(target).write_bytes(winner_bytes)
        linked.append(str(target))
        real_link(source, target)

    monkeypatch.setattr(local.os, "link", racing_link)
    return linked


def test_a_lost_create_race_with_the_same_size_is_reported_as_existing_without_overwriting(
    store: LocalObjectStore, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    winner = bytes(len(GZ_BYTES))  # same size, recognisably the other writer's bytes
    linked = _lose_the_race(monkeypatch, winner)
    result = _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
    assert result.existed is True and result.stored_byte_size == len(GZ_BYTES)
    assert len(linked) == 2  # sidecar and object were both attempted
    assert (root / GZ_KEY).read_bytes() == winner  # never replaced
    assert _files(root) == [GZ_KEY, GZ_KEY + ".meta.json"]  # the loser's temporary file is gone


def test_a_lost_create_race_with_a_different_size_is_a_hash_mismatch_without_overwriting(
    store: LocalObjectStore, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _lose_the_race(monkeypatch, OTHER_GZ_BYTES)
    with pytest.raises(StorageError) as caught:
        _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
    _assert_clean(caught.value, ErrorCode.STORE_HASH_MISMATCH, "size_mismatch", root)
    assert (root / GZ_KEY).read_bytes() == OTHER_GZ_BYTES
    assert _files(root) == [GZ_KEY, GZ_KEY + ".meta.json"]


def test_os_replace_is_never_used(
    store: LocalObjectStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("os.replace/os.rename would overwrite an existing object")

    monkeypatch.setattr(local.os, "replace", forbidden)
    monkeypatch.setattr(local.os, "rename", forbidden)
    _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
    _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
    assert store.get(GZ_KEY).read() == GZ_BYTES


def test_a_failed_write_leaves_no_object_and_no_temporary_file(
    store: LocalObjectStore, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_hard_links(_source: str, _target: Path) -> None:
        raise OSError(95, "Operation not supported: /secret/path/detail")

    monkeypatch.setattr(local.os, "link", no_hard_links)
    with pytest.raises(StorageError) as caught:
        _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
    _assert_clean(caught.value, ErrorCode.STORE_WRITE_FAILED, "io_error", root)
    assert "secret/path" not in f"{caught.value} {caught.value!r}"
    assert _files(root) == []
    assert store.head(GZ_KEY) is None


def test_a_root_that_is_a_file_is_an_io_error(tmp_path: Path) -> None:
    blocker = tmp_path / "not-a-directory"
    blocker.write_bytes(b"x")
    store = LocalObjectStore(blocker)
    with pytest.raises(StorageError) as caught:
        _put(store, ID_KEY, ORIGINAL, StorageCodec.identity)
    _assert_clean(caught.value, ErrorCode.STORE_WRITE_FAILED, "io_error", blocker)
    assert blocker.read_bytes() == b"x"


# --- reads ---------------------------------------------------------------------------------


def test_missing_objects(store: LocalObjectStore, root: Path) -> None:
    assert store.head(ID_KEY) is None
    with pytest.raises(StorageError) as caught:
        store.get(ID_KEY)
    _assert_clean(caught.value, ErrorCode.STORE_NOT_FOUND, "not_found", root)
    assert caught.value.retryable is False
    assert list(store.iter_keys("blobs/sha256/")) == []
    store.delete(ID_KEY)  # deleting a missing object is not an error


def test_oversized_objects_are_refused_in_both_directions(root: Path) -> None:
    small = LocalObjectStore(root, max_object_bytes=len(ORIGINAL) - 1)
    with pytest.raises(StorageError) as caught:
        _put(small, ID_KEY, ORIGINAL, StorageCodec.identity)
    _assert_clean(caught.value, ErrorCode.STORE_WRITE_FAILED, "object_too_large", root)
    assert not root.exists()

    _put(LocalObjectStore(root), ID_KEY, ORIGINAL, StorageCodec.identity)
    with pytest.raises(StorageError) as caught:
        small.get(ID_KEY)
    _assert_clean(caught.value, ErrorCode.STORE_READ_FAILED, "object_too_large", root)
    exact = LocalObjectStore(root, max_object_bytes=len(ORIGINAL))
    assert exact.get(ID_KEY).read() == ORIGINAL


def test_head_reports_no_content_type_when_the_sidecar_is_missing_or_unreadable(
    store: LocalObjectStore, root: Path
) -> None:
    _put(store, ID_KEY, ORIGINAL, StorageCodec.identity)
    sidecar = root / (ID_KEY + ".meta.json")
    for content in (b"not json", b"[]", b'{"content_type": 7}', b"x" * 10_000):
        sidecar.unlink()
        sidecar.write_bytes(content)
        meta = store.head(ID_KEY)
        assert meta is not None and meta.content_type is None
        assert meta.stored_byte_size == len(ORIGINAL)
    sidecar.unlink()
    meta = store.head(ID_KEY)
    assert meta is not None and meta.content_type is None


# --- delete --------------------------------------------------------------------------------


def test_delete_removes_the_object_and_its_sidecar_only(
    store: LocalObjectStore, root: Path
) -> None:
    _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
    _put(store, ID_KEY, ORIGINAL, StorageCodec.identity)
    store.delete(ID_KEY)
    store.delete(ID_KEY)
    assert store.head(ID_KEY) is None
    assert _files(root) == [GZ_KEY, GZ_KEY + ".meta.json"]
    # After a delete the key can be created again (retention, then re-ingestion).
    assert _put(store, ID_KEY, ORIGINAL, StorageCodec.identity).existed is False


# --- listing -------------------------------------------------------------------------------


def test_iter_keys_lists_only_content_addresses_in_sorted_order(
    store: LocalObjectStore, root: Path
) -> None:
    others = [f"other synthetic bytes {index}".encode() for index in range(6)]
    keys = [GZ_KEY, ID_KEY]
    _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
    _put(store, ID_KEY, ORIGINAL, StorageCodec.identity)
    for data in others:
        key = content_address_key(hashlib.sha256(data).hexdigest(), StorageCodec.identity)
        _put(store, key, data, StorageCodec.identity)
        keys.append(key)
    # Things that are not objects: a stray file, a leftover temporary file, a foreign directory.
    shard = root / "blobs" / "sha256" / SHA[:2]
    (shard / "README.txt").write_bytes(b"x")
    (shard / ".tmp-leftover").write_bytes(b"x")
    (root / "blobs" / "sha256" / "zz").mkdir()
    (root / "blobs" / "sha256" / "zz" / SHA).write_bytes(b"x")
    (root / "raw").mkdir()
    (root / "raw" / "doc.htm").write_bytes(b"x")

    assert list(store.iter_keys("")) == sorted(keys)
    assert list(store.iter_keys("blobs/")) == sorted(keys)
    assert list(store.iter_keys(f"blobs/sha256/{SHA[:2]}/")) == sorted([GZ_KEY, ID_KEY])
    assert list(store.iter_keys(f"blobs/sha256/{SHA[:2]}/{SHA[:9]}")) == sorted([GZ_KEY, ID_KEY])
    assert list(store.iter_keys(GZ_KEY)) == [GZ_KEY]
    assert list(store.iter_keys(ID_KEY + ".")) == [GZ_KEY]
    assert list(store.iter_keys("blobs/sha256/" + ("0" * 2) + "/" + "f" * 64)) == []


@pytest.mark.parametrize("prefix", ["raw/", "../", "blobs/sha256/../", "/etc", "blobs/sha256/zz"])
def test_iter_keys_refuses_prefixes_outside_the_namespace(
    store: LocalObjectStore, root: Path, prefix: str
) -> None:
    with pytest.raises(StorageError) as caught:
        store.iter_keys(prefix)
    _assert_clean(caught.value, ErrorCode.STORE_READ_FAILED, "invalid_prefix", root)


# --- confinement ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "key",
    ["../outside", f"../{ID_KEY}", f"blobs/sha256/{SHA[:2]}/../{SHA}", f"/{ID_KEY}",
     f"blobs/sha256/{SHA[:2]}/{SHA}/x", "blobs\\sha256", ID_KEY + ".meta.json", ""],
)
def test_keys_that_are_not_content_addresses_are_refused_by_every_method(
    store: LocalObjectStore, root: Path, key: str
) -> None:
    calls = [
        (lambda: store.get(key), ErrorCode.STORE_READ_FAILED),
        (lambda: store.head(key), ErrorCode.STORE_READ_FAILED),
        (lambda: store.delete(key), ErrorCode.STORE_WRITE_FAILED),
        (lambda: _put(store, key, ORIGINAL, StorageCodec.identity), ErrorCode.STORE_WRITE_FAILED),
    ]
    for call, code in calls:
        with pytest.raises(StorageError) as caught:
            call()
        _assert_clean(caught.value, code, "invalid_key", root)
    assert not root.exists()


def test_a_symlinked_directory_cannot_lead_out_of_the_root(
    store: LocalObjectStore, root: Path, tmp_path: Path
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / SHA).write_bytes(ORIGINAL)
    (root / "blobs" / "sha256").mkdir(parents=True)
    (root / "blobs" / "sha256" / SHA[:2]).symlink_to(outside, target_is_directory=True)

    calls = [
        (lambda: store.get(ID_KEY), ErrorCode.STORE_READ_FAILED),
        (lambda: store.head(ID_KEY), ErrorCode.STORE_READ_FAILED),
        (lambda: store.delete(ID_KEY), ErrorCode.STORE_WRITE_FAILED),
        (lambda: _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip), ErrorCode.STORE_WRITE_FAILED),
    ]
    for call, code in calls:
        with pytest.raises(StorageError) as caught:
            call()
        _assert_clean(caught.value, code, "path_escape", root)
    assert sorted(path.name for path in outside.iterdir()) == [SHA]  # untouched, nothing added
    assert list(store.iter_keys("")) == []  # a linked directory is not listed either


def test_a_symlink_in_place_of_an_object_is_never_followed(
    store: LocalObjectStore, root: Path, tmp_path: Path
) -> None:
    secret = tmp_path / "outside-secret"
    secret.write_bytes(ORIGINAL)
    shard = root / "blobs" / "sha256" / SHA[:2]
    shard.mkdir(parents=True)
    (shard / SHA).symlink_to(secret)

    for call, code in [
        (lambda: store.get(ID_KEY), ErrorCode.STORE_READ_FAILED),
        (lambda: store.head(ID_KEY), ErrorCode.STORE_READ_FAILED),
        (lambda: _put(store, ID_KEY, ORIGINAL, StorageCodec.identity),
         ErrorCode.STORE_WRITE_FAILED),
    ]:
        with pytest.raises(StorageError) as caught:
            call()
        _assert_clean(caught.value, code, "io_error", root)
    assert list(store.iter_keys("")) == []
    assert secret.read_bytes() == ORIGINAL
