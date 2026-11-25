"""Local filesystem ``ObjectStore`` adapter for development and tests (G §8; ADR-0005).

Same contract as the S3 adapter (``base.py``), without any network: an object lives at
``{root}/{key}`` and its content type in the sidecar ``{root}/{key}.meta.json``. ``volume`` is the
name used in ``local://{volume}/{key}`` storage URIs (G §8: volume ``cii-artifacts`` mounted at
``/var/lib/cii/artifacts``); it is not a directory.

Immutability
    An object is written to a temporary file in the destination directory, flushed to disk and
    then published with ``os.link``, which fails if the name already exists. An existing object is
    therefore never replaced, not even by a concurrent writer, and a reader never sees a partial
    object. ``os.replace`` is deliberately not used: it overwrites. A filesystem without hard
    links cannot host this adapter (the put fails with ``STORE_WRITE_FAILED``).

Verification
    Exactly as for S3: before anything is written, the SHA-256 of the original bytes (gzip is
    decompressed with a bound) must equal the digest in the key.

Confinement
    Keys are validated content addresses, so they contain no separators or dot segments of their
    own. In addition the resolved directory of every object must stay under the resolved root,
    and symbolic links are never followed to an object.

Errors are ``StorageError`` with fixed messages and ``details`` limited to ``component``,
``provider`` and ``failure``; paths never appear in them.
"""

from __future__ import annotations

import io
import json
import os
import re
import stat
import tempfile
from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path
from typing import BinaryIO

from cii.config import ConfigurationError
from cii.contracts.enums import ErrorCode, StorageCodec
from cii.contracts.errors import StorageError
from cii.contracts.storage import ObjectMeta, PutResult
from cii.platform.objectstore.codec import (
    DEFAULT_MAX_DECOMPRESSED_BYTES,
    KEY_NAMESPACE,
    is_content_address,
    read_stored_bytes,
    require_content_type,
    require_listing_prefix,
    require_valid_key,
    storage_failure,
    verify_content_address,
)

_PROVIDER = "local"
_VOLUME = re.compile(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]")
_SHARD = re.compile(r"[0-9a-f]{2}")
_META_SUFFIX = ".meta.json"
_TEMP_PREFIX = ".tmp-"
_MAX_META_BYTES = 4096
_NO_FOLLOW = getattr(os, "O_NOFOLLOW", 0)
_BINARY = getattr(os, "O_BINARY", 0)


def _is_positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


class LocalObjectStore:
    """``ObjectStore`` on a local directory tree (development and tests)."""

    def __init__(
        self,
        root: Path,
        volume: str = "cii-artifacts",
        *,
        max_object_bytes: int = 256 * 1024 * 1024,
        max_original_bytes: int = DEFAULT_MAX_DECOMPRESSED_BYTES,
    ) -> None:
        if not _VOLUME.fullmatch(volume) or ".." in volume:
            raise ConfigurationError(
                "Local object store volume must be 3 to 63 lower-case letters, digits, hyphens "
                "or dots, starting and ending with a letter or digit"
            )
        if not _is_positive_int(max_object_bytes) or not _is_positive_int(max_original_bytes):
            raise ConfigurationError("Local object store size limits must be positive integers")
        self._root = Path(root).resolve()
        self._volume = volume
        self._max_object_bytes = max_object_bytes
        self._max_original_bytes = max_original_bytes

    def __repr__(self) -> str:
        return f"LocalObjectStore(volume={self._volume!r})"

    def storage_uri(self, key: str) -> str:
        """``local://{volume}/{key}`` for ``storage_location.storage_uri`` (ADR-0005 decision 8)."""
        require_valid_key(key, ErrorCode.STORE_READ_FAILED, provider=_PROVIDER)
        return f"local://{self._volume}/{key}"

    # --- port ------------------------------------------------------------------------------

    def put(self, key: str, src: BinaryIO, *, content_type: str, codec: StorageCodec) -> PutResult:
        code = ErrorCode.STORE_WRITE_FAILED
        require_valid_key(key, code, codec, provider=_PROVIDER)
        require_content_type(content_type, provider=_PROVIDER)
        data = read_stored_bytes(src, max_bytes=self._max_object_bytes, provider=_PROVIDER)
        verify_content_address(
            key, data, codec, max_original_bytes=self._max_original_bytes, provider=_PROVIDER
        )
        size = len(data)
        path = self._path(key, code)

        existing = self._stored_size(path, code)
        if existing is not None:
            return self._reconcile(existing, key, size, codec)

        meta = json.dumps(
            {"codec": codec.value, "content_type": content_type}, sort_keys=True
        ).encode("utf-8")
        created = False
        failed = False
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if self._confined(path):
                # First writer wins for the sidecar too; it is written before the object so that
                # a visible object always has its content type.
                _publish(path.with_name(path.name + _META_SUFFIX), meta)
                created = _publish(path, data)
            else:
                failed = True
        except OSError:
            failed = True
        if failed:
            raise self._io_error(code)

        stored = self._stored_size(path, code)
        if stored is None:
            raise storage_failure(
                code,
                retryable=True,
                failure="write_not_visible",
                message="The local object store does not show the object after the write.",
                provider=_PROVIDER,
            )
        if not created:
            # A concurrent writer published the object first; it is never replaced.
            return self._reconcile(stored, key, size, codec)
        if stored != size:
            raise storage_failure(
                ErrorCode.STORE_HASH_MISMATCH,
                failure="stored_size_mismatch",
                message="The stored object does not have the size that was written.",
                provider=_PROVIDER,
            )
        return PutResult(key=key, existed=False, stored_byte_size=size, codec=codec)

    def get(self, key: str) -> BinaryIO:
        code = ErrorCode.STORE_READ_FAILED
        require_valid_key(key, code, provider=_PROVIDER)
        path = self._path(key, code)
        outcome = "ok"
        data = b""
        try:
            descriptor = os.open(path, os.O_RDONLY | _NO_FOLLOW | _BINARY)
            with os.fdopen(descriptor, "rb") as handle:
                status = os.fstat(handle.fileno())
                if not stat.S_ISREG(status.st_mode):
                    outcome = "io_error"
                elif status.st_size > self._max_object_bytes:
                    outcome = "too_large"
                else:
                    data = handle.read(self._max_object_bytes + 1)
        except FileNotFoundError:
            outcome = "missing"
        except OSError:
            outcome = "io_error"
        if outcome == "missing":
            raise storage_failure(
                ErrorCode.STORE_NOT_FOUND,
                failure="not_found",
                message="The requested object does not exist.",
                provider=_PROVIDER,
            )
        if outcome == "too_large" or len(data) > self._max_object_bytes:
            raise storage_failure(
                code,
                failure="object_too_large",
                message="The object is larger than the configured size limit.",
                provider=_PROVIDER,
            )
        if outcome != "ok":
            raise self._io_error(code)
        return io.BytesIO(data)

    def head(self, key: str) -> ObjectMeta | None:
        code = ErrorCode.STORE_READ_FAILED
        require_valid_key(key, code, provider=_PROVIDER)
        path = self._path(key, code)
        size = self._stored_size(path, code)
        if size is None:
            return None
        return ObjectMeta(key=key, stored_byte_size=size, content_type=_content_type(path))

    def delete(self, key: str) -> None:
        """Remove one object (retention and purge processes of E §7 only). Idempotent."""
        code = ErrorCode.STORE_WRITE_FAILED
        require_valid_key(key, code, provider=_PROVIDER)
        path = self._path(key, code)
        failed = False
        try:
            for target in (path, path.with_name(path.name + _META_SUFFIX)):
                with suppress(FileNotFoundError):
                    os.unlink(target)
        except OSError:
            failed = True
        if failed:
            raise self._io_error(code)

    def iter_keys(self, prefix: str) -> Iterator[str]:
        """Yield the content-addressed keys that start with ``prefix``, in sorted order."""
        require_listing_prefix(prefix, provider=_PROVIDER)
        return self._iter_tree(prefix)

    # --- internals -------------------------------------------------------------------------

    def _iter_tree(self, prefix: str) -> Iterator[str]:
        base = self._root.joinpath(*KEY_NAMESPACE.strip("/").split("/"))
        for shard in self._names(base, directories=True):
            shard_prefix = f"{KEY_NAMESPACE}{shard}/"
            if not _SHARD.fullmatch(shard) or not (
                shard_prefix.startswith(prefix) or prefix.startswith(shard_prefix)
            ):
                continue
            for name in self._names(base / shard, directories=False):
                key = shard_prefix + name
                if key.startswith(prefix) and is_content_address(key):
                    yield key

    def _names(self, directory: Path, *, directories: bool) -> list[str]:
        """Sorted entry names of one directory (real directories or regular files, no links)."""
        names: list[str] = []
        failed = False
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    matches = (
                        entry.is_dir(follow_symlinks=False)
                        if directories
                        else entry.is_file(follow_symlinks=False)
                    )
                    if matches:
                        names.append(entry.name)
        except FileNotFoundError:
            return []
        except OSError:
            failed = True
        if failed:
            raise self._io_error(ErrorCode.STORE_READ_FAILED)
        return sorted(names)

    def _path(self, key: str, code: ErrorCode) -> Path:
        path = self._root.joinpath(*key.split("/"))
        if not self._confined(path):
            raise storage_failure(
                code,
                failure="path_escape",
                message="The object path leaves the local object store root.",
                provider=_PROVIDER,
            )
        return path

    def _confined(self, path: Path) -> bool:
        """True if the object's directory, with symbolic links resolved, is under the root."""
        try:
            return path.parent.resolve().is_relative_to(self._root)
        except (OSError, RuntimeError):
            return False

    def _stored_size(self, path: Path, code: ErrorCode) -> int | None:
        """Size of a stored object; ``None`` if absent; an error for anything but a regular file."""
        failed = False
        size: int | None = None
        try:
            status = os.lstat(path)
            if stat.S_ISREG(status.st_mode):
                size = status.st_size
            else:
                failed = True
        except FileNotFoundError:
            return None
        except OSError:
            failed = True
        if failed:
            raise self._io_error(code)
        return size

    def _reconcile(self, stored: int, key: str, size: int, codec: StorageCodec) -> PutResult:
        if stored != size:
            raise storage_failure(
                ErrorCode.STORE_HASH_MISMATCH,
                failure="size_mismatch",
                message="An object with this key exists with a different size.",
                provider=_PROVIDER,
            )
        return PutResult(key=key, existed=True, stored_byte_size=size, codec=codec)

    @staticmethod
    def _io_error(code: ErrorCode) -> StorageError:
        return storage_failure(
            code,
            failure="io_error",
            message="The local object store could not read or write the object.",
            provider=_PROVIDER,
        )


def _publish(target: Path, data: bytes) -> bool:
    """Atomically create ``target`` with ``data``; ``False`` (no change) if it already exists."""
    descriptor, temporary = tempfile.mkstemp(dir=target.parent, prefix=_TEMP_PREFIX)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temporary, target)  # atomic; fails instead of replacing an existing name
        except FileExistsError:
            return False
    finally:
        with suppress(FileNotFoundError):
            os.unlink(temporary)
    _sync_directory(target.parent)
    return True


def _sync_directory(directory: Path) -> None:
    """Best-effort durability of the new directory entry (not available on every platform)."""
    with suppress(OSError):
        descriptor = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _content_type(path: Path) -> str | None:
    """Content type recorded in the sidecar; ``None`` if it is missing or unreadable."""
    try:
        descriptor = os.open(
            path.with_name(path.name + _META_SUFFIX), os.O_RDONLY | _NO_FOLLOW | _BINARY
        )
        with os.fdopen(descriptor, "rb") as handle:
            raw = handle.read(_MAX_META_BYTES + 1)
        if len(raw) > _MAX_META_BYTES:
            return None
        decoded = json.loads(raw)
    except (OSError, ValueError, RecursionError):
        return None
    value = decoded.get("content_type") if isinstance(decoded, dict) else None
    return value if isinstance(value, str) and value else None


__all__ = ["LocalObjectStore"]
