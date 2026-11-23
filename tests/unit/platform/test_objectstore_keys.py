"""REG-U-01-style content-address key derivation (ADR-0005 decision 5; G §8; E §3.4)."""

from __future__ import annotations

import hashlib

import pytest

from cii.contracts.enums import StorageCodec
from cii.platform.objectstore.keys import (
    InvalidObjectKey,
    content_address_key,
    digest_of_key,
    validate_object_key,
)

SHA = hashlib.sha256(b"original bytes").hexdigest()


def test_key_is_a_pure_function_of_digest_and_codec() -> None:
    assert content_address_key(SHA, StorageCodec.identity) == f"blobs/sha256/{SHA[:2]}/{SHA}"
    assert content_address_key(SHA, StorageCodec.gzip) == f"blobs/sha256/{SHA[:2]}/{SHA}.gz"
    assert content_address_key(SHA, StorageCodec.gzip) == content_address_key(
        SHA, StorageCodec.gzip
    )


@pytest.mark.parametrize("digest", [SHA.upper(), SHA[:-1], "../" + SHA[3:], ""])
def test_rejects_malformed_digests(digest: str) -> None:
    with pytest.raises(InvalidObjectKey):
        content_address_key(digest, StorageCodec.identity)


@pytest.mark.parametrize(
    ("key", "codec"),
    [
        (f"blobs/sha256/zz/{SHA}", None),
        (f"blobs/sha256/{SHA[:2]}/{SHA}.bz2", None),
        (f"raw/0000029915/{SHA}", None),
        (f"blobs/sha256/{SHA[:2]}/../{SHA}", None),
        (f"blobs/sha256/{SHA[:2]}/{SHA}", StorageCodec.gzip),
        (f"blobs/sha256/{SHA[:2]}/{SHA}.gz", StorageCodec.identity),
    ],
)
def test_rejects_keys_outside_the_content_address_rule(key: str, codec) -> None:
    with pytest.raises(InvalidObjectKey):
        validate_object_key(key, codec)


def test_digest_round_trip() -> None:
    for codec in StorageCodec:
        assert digest_of_key(content_address_key(SHA, codec)) == SHA
