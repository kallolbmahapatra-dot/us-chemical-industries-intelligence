"""Storage codecs and shared put-protocol checks (G §8; ADR-0017 D-07).

Deterministic gzip, codec selection by content type, bounded decompression, content-address
verification over the ORIGINAL bytes, and the argument checks shared by the S3 and local adapters.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import zlib
from typing import Any

import pytest

from cii.contracts.enums import ErrorCode, StorageCodec
from cii.contracts.errors import StorageError
from cii.platform.objectstore.codec import (
    DEFAULT_MAX_DECOMPRESSED_BYTES,
    GZIP_LEVEL,
    KEY_NAMESPACE,
    codec_for_content_type,
    decode_from_storage,
    encode_for_storage,
    gzip_deterministic,
    is_content_address,
    original_sha256,
    read_stored_bytes,
    require_content_type,
    require_listing_prefix,
    require_valid_key,
    storage_failure,
    verify_content_address,
)
from cii.platform.objectstore.keys import content_address_key

ORIGINAL = b"<html>" + b"synthetic filing text, not SEC data. " * 200 + b"</html>"
SHA = hashlib.sha256(ORIGINAL).hexdigest()
GZ_KEY = content_address_key(SHA, StorageCodec.gzip)
ID_KEY = content_address_key(SHA, StorageCodec.identity)


def _assert_clean(error: StorageError, code: ErrorCode, failure: str) -> None:
    assert (error.code, error.details["failure"]) == (code, failure)
    assert error.details["component"] == "object_store"
    assert set(error.details) <= {"component", "provider", "failure", "http_status"}
    assert error.__cause__ is None and error.__context__ is None


# --- deterministic gzip --------------------------------------------------------------------


def test_gzip_is_deterministic_for_the_same_bytes() -> None:
    first, second = gzip_deterministic(ORIGINAL), gzip_deterministic(bytes(ORIGINAL))
    assert first == second
    assert gzip_deterministic(ORIGINAL + b"x") != first
    assert len(first) < len(ORIGINAL)


def test_gzip_header_has_mtime_zero_no_file_name_and_a_fixed_os_byte() -> None:
    stored = gzip_deterministic(ORIGINAL)
    assert stored[:4] == b"\x1f\x8b\x08\x00"  # magic, deflate, FLG=0: no FNAME/FCOMMENT/FEXTRA
    assert stored[4:8] == b"\x00\x00\x00\x00"  # MTIME = 0
    assert stored[8:10] == b"\x00\xff"  # XFL = 0 (level 6), OS = 255 on every platform
    assert int.from_bytes(stored[-8:-4], "little") == zlib.crc32(ORIGINAL)
    assert int.from_bytes(stored[-4:], "little") == len(ORIGINAL)


def test_gzip_uses_level_6_and_is_readable_by_the_standard_library() -> None:
    assert GZIP_LEVEL == 6
    reference = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=reference, mode="wb", compresslevel=6, mtime=0) as out:
        out.write(ORIGINAL)
    assert gzip_deterministic(ORIGINAL) == reference.getvalue()
    assert gzip.decompress(gzip_deterministic(ORIGINAL)) == ORIGINAL
    assert gzip.decompress(gzip_deterministic(b"")) == b""


# --- codec selection (G §8) ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("content_type", "codec"),
    [
        ("text/html", StorageCodec.gzip),
        ("text/html; charset=utf-8", StorageCodec.gzip),
        ("TEXT/PLAIN", StorageCodec.gzip),
        ("text/xml", StorageCodec.gzip),
        ("text/csv", StorageCodec.gzip),
        ("application/json", StorageCodec.gzip),
        (" application/json ; charset=utf-8", StorageCodec.gzip),
        ("application/x-ndjson", StorageCodec.gzip),
        ("application/jsonl", StorageCodec.gzip),
        ("application/xml", StorageCodec.gzip),
        ("application/xhtml+xml", StorageCodec.gzip),
        ("application/atom+xml", StorageCodec.gzip),
        ("application/ld+json", StorageCodec.gzip),
        ("application/pdf", StorageCodec.identity),
        ("application/zip", StorageCodec.identity),
        ("application/gzip", StorageCodec.identity),
        ("application/octet-stream", StorageCodec.identity),
        ("image/jpeg", StorageCodec.identity),
        ("application/vnd.ms-excel", StorageCodec.identity),
        ("", StorageCodec.identity),
        (None, StorageCodec.identity),
    ],
)
def test_codec_for_content_type(content_type: str | None, codec: StorageCodec) -> None:
    assert codec_for_content_type(content_type) is codec


def test_encode_and_decode_round_trip_for_both_codecs() -> None:
    stored = encode_for_storage(ORIGINAL, StorageCodec.gzip)
    assert stored == gzip_deterministic(ORIGINAL)
    assert decode_from_storage(stored, StorageCodec.gzip) == ORIGINAL
    assert encode_for_storage(ORIGINAL, StorageCodec.identity) == ORIGINAL
    assert decode_from_storage(ORIGINAL, StorageCodec.identity) == ORIGINAL
    assert decode_from_storage(gzip_deterministic(b""), StorageCodec.gzip) == b""
    # A standard-library gzip stream (level 9, any header) decodes too.
    assert decode_from_storage(gzip.compress(ORIGINAL), StorageCodec.gzip) == ORIGINAL


# --- corrupt and hostile gzip --------------------------------------------------------------

GZ = gzip_deterministic(ORIGINAL)
CORRUPT = [
    ("empty", b""),
    ("not_gzip", b"plain bytes that are not gzip"),
    ("zlib_container", zlib.compress(ORIGINAL)),
    ("truncated_header", GZ[:6]),
    ("truncated_body", GZ[: len(GZ) // 2]),
    ("truncated_trailer", GZ[:-1]),
    ("bad_crc", GZ[:-8] + bytes(4) + GZ[-4:]),
    ("bad_length", GZ[:-4] + bytes(4)),
    ("trailing_garbage", GZ + b"x"),
    ("second_member", GZ + GZ),
    ("flipped_byte", GZ[:20] + bytes([GZ[20] ^ 0xFF]) + GZ[21:]),
]


@pytest.mark.parametrize(("case", "stored"), CORRUPT, ids=[case for case, _ in CORRUPT])
def test_corrupt_gzip_is_rejected_as_a_hash_mismatch(case: str, stored: bytes) -> None:
    for call in (
        lambda: decode_from_storage(stored, StorageCodec.gzip),
        lambda: original_sha256(stored, StorageCodec.gzip),
        lambda: verify_content_address(GZ_KEY, stored, StorageCodec.gzip),
    ):
        with pytest.raises(StorageError) as caught:
            call()
        # A flipped byte may still inflate; then the digest no longer matches the key.
        assert caught.value.code is ErrorCode.STORE_HASH_MISMATCH
        assert caught.value.retryable is False
        assert caught.value.__cause__ is None and caught.value.__context__ is None


def test_decompression_is_bounded() -> None:
    bomb = gzip_deterministic(bytes(20 * 1024 * 1024))  # 20 MiB of zeros in about 20 kB
    assert len(bomb) < 64 * 1024
    with pytest.raises(StorageError) as caught:
        decode_from_storage(bomb, StorageCodec.gzip, max_decompressed_bytes=1024 * 1024)
    _assert_clean(caught.value, ErrorCode.STORE_READ_FAILED, "decompressed_too_large")
    with pytest.raises(StorageError) as caught:
        original_sha256(bomb, StorageCodec.gzip, max_original_bytes=1024 * 1024)
    _assert_clean(caught.value, ErrorCode.STORE_READ_FAILED, "decompressed_too_large")
    with pytest.raises(StorageError) as caught:
        decode_from_storage(ORIGINAL, StorageCodec.identity, max_decompressed_bytes=10)
    _assert_clean(caught.value, ErrorCode.STORE_READ_FAILED, "decompressed_too_large")


def test_the_limit_is_inclusive() -> None:
    exact = len(ORIGINAL)
    assert decode_from_storage(GZ, StorageCodec.gzip, max_decompressed_bytes=exact) == ORIGINAL
    assert original_sha256(GZ, StorageCodec.gzip, max_original_bytes=exact) == SHA
    with pytest.raises(StorageError):
        decode_from_storage(GZ, StorageCodec.gzip, max_decompressed_bytes=exact - 1)
    assert DEFAULT_MAX_DECOMPRESSED_BYTES == 1024**3


@pytest.mark.parametrize("limit", [0, -1])
def test_a_non_positive_limit_is_a_programming_error(limit: int) -> None:
    with pytest.raises(ValueError, match="positive"):
        decode_from_storage(GZ, StorageCodec.gzip, max_decompressed_bytes=limit)
    with pytest.raises(ValueError, match="positive"):
        read_stored_bytes(io.BytesIO(b""), max_bytes=limit)


# --- content-address verification over the original bytes ------------------------------------


def test_original_sha256_is_the_digest_of_the_uncompressed_bytes() -> None:
    assert original_sha256(GZ, StorageCodec.gzip) == SHA
    assert original_sha256(gzip.compress(ORIGINAL, 1), StorageCodec.gzip) == SHA
    assert original_sha256(ORIGINAL, StorageCodec.identity) == SHA
    assert original_sha256(GZ, StorageCodec.identity) == hashlib.sha256(GZ).hexdigest() != SHA


def test_verify_content_address_accepts_matching_content() -> None:
    verify_content_address(GZ_KEY, GZ, StorageCodec.gzip)
    verify_content_address(GZ_KEY, gzip.compress(ORIGINAL, 9), StorageCodec.gzip)
    verify_content_address(ID_KEY, ORIGINAL, StorageCodec.identity)


@pytest.mark.parametrize(
    ("key", "stored", "codec", "code", "failure"),
    [
        (ID_KEY, ORIGINAL + b"tampered", StorageCodec.identity,
         ErrorCode.STORE_HASH_MISMATCH, "content_hash_mismatch"),
        (GZ_KEY, gzip_deterministic(ORIGINAL + b"tampered"), StorageCodec.gzip,
         ErrorCode.STORE_HASH_MISMATCH, "content_hash_mismatch"),
        # Compressed bytes under an identity key: the digest is over what is stored as-is.
        (ID_KEY, GZ, StorageCodec.identity, ErrorCode.STORE_HASH_MISMATCH, "content_hash_mismatch"),
        (GZ_KEY, ORIGINAL, StorageCodec.gzip, ErrorCode.STORE_HASH_MISMATCH, "invalid_gzip"),
        (ID_KEY, ORIGINAL, StorageCodec.gzip, ErrorCode.STORE_WRITE_FAILED, "invalid_key"),
        (GZ_KEY, GZ, StorageCodec.identity, ErrorCode.STORE_WRITE_FAILED, "invalid_key"),
        ("raw/doc.htm", ORIGINAL, StorageCodec.identity, ErrorCode.STORE_WRITE_FAILED,
         "invalid_key"),
    ],
)
def test_verify_content_address_rejections(
    key: str, stored: bytes, codec: StorageCodec, code: ErrorCode, failure: str
) -> None:
    with pytest.raises(StorageError) as caught:
        verify_content_address(key, stored, codec, provider="s3")
    _assert_clean(caught.value, code, failure)
    assert caught.value.details["provider"] == "s3"
    assert caught.value.retryable is False


def test_an_object_too_large_to_verify_is_not_writable() -> None:
    zeros = bytes(4 * 1024 * 1024)
    key = content_address_key(hashlib.sha256(zeros).hexdigest(), StorageCodec.gzip)
    with pytest.raises(StorageError) as caught:
        verify_content_address(
            key, gzip_deterministic(zeros), StorageCodec.gzip, max_original_bytes=1024
        )
    _assert_clean(caught.value, ErrorCode.STORE_WRITE_FAILED, "decompressed_too_large")


# --- shared argument checks ------------------------------------------------------------------


class _ShortReads(io.RawIOBase):
    """A raw stream that returns at most three bytes per read."""

    def __init__(self, data: bytes) -> None:
        self._inner = io.BytesIO(data)

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        chunk = self._inner.read(min(3, len(buffer)))
        buffer[: len(chunk)] = chunk
        return len(chunk)


class _Failing(io.RawIOBase):
    def readable(self) -> bool:
        return True

    def read(self, _size: int = -1) -> bytes:
        raise OSError("disk detail that must not leak")


def test_read_stored_bytes_reads_everything_within_the_limit() -> None:
    assert read_stored_bytes(io.BytesIO(ORIGINAL), max_bytes=len(ORIGINAL)) == ORIGINAL
    assert read_stored_bytes(io.BytesIO(b""), max_bytes=1) == b""
    short_reads: Any = _ShortReads(b"0123456789")
    assert read_stored_bytes(short_reads, max_bytes=10) == b"0123456789"


def test_read_stored_bytes_refuses_more_than_the_limit_without_reading_it_all() -> None:
    source = io.BytesIO(bytes(5000))
    with pytest.raises(StorageError) as caught:
        read_stored_bytes(source, max_bytes=100)
    _assert_clean(caught.value, ErrorCode.STORE_WRITE_FAILED, "object_too_large")
    assert source.tell() == 101  # one byte past the limit, never the whole source


def test_read_stored_bytes_translates_unreadable_sources() -> None:
    sources: list[Any] = [_Failing(), io.StringIO("text, not bytes")]
    for source in sources:
        with pytest.raises(StorageError) as caught:
            read_stored_bytes(source, max_bytes=100, provider="local")
        _assert_clean(caught.value, ErrorCode.STORE_WRITE_FAILED, "source_unreadable")
        assert "disk detail" not in f"{caught.value} {caught.value!r}"


@pytest.mark.parametrize(
    "content_type",
    ["text/html", "text/html; charset=utf-8", "application/json", "application/xhtml+xml",
     "application/vnd.ms-excel", "image/svg+xml", "application/x-ndjson"],
)
def test_plain_media_types_are_accepted(content_type: str) -> None:
    assert require_content_type(content_type) == content_type


@pytest.mark.parametrize(
    "content_type",
    ["", "html", "text/", "/html", "text/html\r\nx-injected: 1", "text/html\x00", "text/hтml",
     " text/html", "text/html ", "text/html;  charset=utf-8", "text/html\tcharset", "a" * 300,
     "text html/x"],
)
def test_unsafe_content_types_are_refused(content_type: str) -> None:
    with pytest.raises(StorageError) as caught:
        require_content_type(content_type, provider="s3")
    _assert_clean(caught.value, ErrorCode.STORE_WRITE_FAILED, "invalid_content_type")
    assert "x-injected" not in f"{caught.value} {caught.value!r}"


@pytest.mark.parametrize(
    ("prefix", "listed"),
    [
        ("", KEY_NAMESPACE),
        ("blob", KEY_NAMESPACE),  # plain string-prefix semantics, like the in-memory reference
        ("blobs/", KEY_NAMESPACE),
        ("blobs/sha256", KEY_NAMESPACE),
        ("blobs/sha256/", "blobs/sha256/"),
        ("blobs/sha256/a", "blobs/sha256/a"),
        ("blobs/sha256/ab", "blobs/sha256/ab"),
        ("blobs/sha256/ab/", "blobs/sha256/ab/"),
        (f"blobs/sha256/{SHA[:2]}/{SHA[:10]}", f"blobs/sha256/{SHA[:2]}/{SHA[:10]}"),
        (ID_KEY, ID_KEY),
        (ID_KEY + ".", ID_KEY + "."),
        (GZ_KEY, GZ_KEY),
    ],
)
def test_listing_prefixes_stay_inside_the_content_address_namespace(
    prefix: str, listed: str
) -> None:
    assert require_listing_prefix(prefix) == listed
    assert require_listing_prefix(prefix).startswith(KEY_NAMESPACE)


@pytest.mark.parametrize(
    "prefix",
    ["raw/", "blobx", "blobs/sha512/", "blobs/sha256/../", "blobs/sha256/zz", "blobs/sha256/abc",
     "blobs/sha256/ab/../", "/blobs/sha256/", "blobs/sha256//", GZ_KEY + "x", ID_KEY + ".bz2",
     "blobs/sha256/AB", "..", "%2e%2e/"],
)
def test_listing_prefixes_outside_the_namespace_are_refused(prefix: str) -> None:
    with pytest.raises(StorageError) as caught:
        require_listing_prefix(prefix, provider="local")
    _assert_clean(caught.value, ErrorCode.STORE_READ_FAILED, "invalid_prefix")


def test_require_valid_key_uses_the_callers_code() -> None:
    assert require_valid_key(GZ_KEY, ErrorCode.STORE_READ_FAILED) == GZ_KEY
    assert require_valid_key(GZ_KEY, ErrorCode.STORE_WRITE_FAILED, StorageCodec.gzip) == GZ_KEY
    for code in (ErrorCode.STORE_READ_FAILED, ErrorCode.STORE_WRITE_FAILED):
        with pytest.raises(StorageError) as caught:
            require_valid_key(f"../{ID_KEY}", code)
        _assert_clean(caught.value, code, "invalid_key")
    assert is_content_address(ID_KEY) and is_content_address(GZ_KEY)
    assert not is_content_address(ID_KEY + ".meta.json")


def test_storage_failure_details_are_a_fixed_set_of_slugs() -> None:
    error = storage_failure(
        ErrorCode.STORE_READ_FAILED, failure="unavailable", message="Unavailable.",
        retryable=True, provider="s3", http_status=503,
    )
    assert error.details == {
        "component": "object_store", "provider": "s3", "failure": "unavailable",
        "http_status": 503,
    }
    assert error.retryable is True
    bare = storage_failure(ErrorCode.STORE_NOT_FOUND, failure="not_found", message="Missing.")
    assert bare.details == {"component": "object_store", "failure": "not_found"}
