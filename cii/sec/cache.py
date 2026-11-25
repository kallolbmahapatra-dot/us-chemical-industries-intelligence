"""Cache index of SEC API JSON responses (G §3.1 steps 4 and 6, §3.2 row 304, §3.5).

What it is for
    * TTL hits: a snapshot younger than its TTL is returned without any request
      (``from_cache=True``; submissions 12 h, Company Facts 24 h, submissions pages 12 h or
      immutable once every filing on the page is older than one year).
    * Conditional GET: the ETag and Last-Modified of the last 200 are sent as ``If-None-Match`` /
      ``If-Modified-Since``; a 304 reuses the cached body and updates ``validated_at`` only (the
      artifact's ``retrieved_at`` stays the one of the 200 that produced the bytes).

What it is not
    The audit record of what was used is the snapshot *artifact* the caller registers
    (content-addressed, G §3.5). This index is a disposable accelerator: losing it costs one
    unconditional request. Bodies are keyed by their SHA-256 and re-hashed when read back, so a
    corrupt or substituted body is a miss, never a wrong answer.

Implementations: ``InMemorySecCache`` (tests, offline composition) and ``JsonFileSecCache`` (one
JSON index plus content-addressed body files under a private directory; file names are SHA-256
digests, never SEC-provided names).
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import tempfile
import threading
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, BinaryIO, Protocol, runtime_checkable

SUBMISSIONS_TTL = timedelta(hours=12)
COMPANYFACTS_TTL = timedelta(hours=24)
SUBMISSIONS_PAGE_TTL = timedelta(hours=12)
PAGE_IMMUTABLE_AFTER = timedelta(days=365)

_SHA256 = re.compile(r"[0-9a-f]{64}")
_INDEX_NAME = "index.json"
_BODIES = "bodies"
_MAX_INDEX_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class CacheEntry:
    """The last 200 response of one URL, plus when it was last confirmed (200 or 304)."""

    url: str
    sha256: str
    byte_size: int
    http_status: int
    retrieved_at: datetime
    validated_at: datetime
    etag: str | None
    last_modified: str | None
    content_type: str | None
    immutable: bool = False

    def fresh(self, now: datetime, ttl: timedelta) -> bool:
        return self.immutable or now - self.validated_at < ttl

    def to_json(self) -> dict[str, Any]:
        data = asdict(self)
        data["retrieved_at"] = self.retrieved_at.isoformat()
        data["validated_at"] = self.validated_at.isoformat()
        return data

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> CacheEntry:
        entry = cls(
            url=str(data["url"]),
            sha256=str(data["sha256"]),
            byte_size=int(data["byte_size"]),
            http_status=int(data["http_status"]),
            retrieved_at=datetime.fromisoformat(str(data["retrieved_at"])),
            validated_at=datetime.fromisoformat(str(data["validated_at"])),
            etag=_optional_text(data.get("etag")),
            last_modified=_optional_text(data.get("last_modified")),
            content_type=_optional_text(data.get("content_type")),
            immutable=bool(data.get("immutable", False)),
        )
        if not _SHA256.fullmatch(entry.sha256) or entry.retrieved_at.tzinfo is None:
            raise ValueError("invalid cache entry")
        return entry


def _optional_text(value: object) -> str | None:
    return None if value is None else str(value)


@runtime_checkable
class SecCache(Protocol):
    def get(self, url: str) -> CacheEntry | None: ...

    def open_body(self, entry: CacheEntry) -> BinaryIO | None:
        """The cached bytes of ``entry`` (the caller re-hashes them), or ``None`` if missing."""
        ...

    def store(self, entry: CacheEntry, body: Path) -> None:
        """Remember ``entry`` with a copy of the bytes in ``body`` (the file stays untouched)."""
        ...

    def touch(self, url: str, validated_at: datetime) -> CacheEntry | None: ...

    def forget(self, url: str) -> None: ...


class InMemorySecCache:
    def __init__(self) -> None:
        self._entries: dict[str, CacheEntry] = {}
        self._bodies: dict[str, bytes] = {}
        self._lock = threading.Lock()

    def get(self, url: str) -> CacheEntry | None:
        with self._lock:
            return self._entries.get(url)

    def open_body(self, entry: CacheEntry) -> BinaryIO | None:
        with self._lock:
            body = self._bodies.get(entry.sha256)
        return None if body is None else io.BytesIO(body)

    def store(self, entry: CacheEntry, body: Path) -> None:
        data = body.read_bytes()
        with self._lock:
            self._bodies[entry.sha256] = data
            self._entries[entry.url] = entry

    def touch(self, url: str, validated_at: datetime) -> CacheEntry | None:
        with self._lock:
            entry = self._entries.get(url)
            if entry is None:
                return None
            updated = replace(entry, validated_at=validated_at)
            self._entries[url] = updated
            return updated

    def forget(self, url: str) -> None:
        with self._lock:
            self._entries.pop(url, None)

    def corrupt_body_for_test(self, sha256: str, data: bytes) -> None:
        """Replace a stored body (tests of the re-hash on read)."""
        with self._lock:
            self._bodies[sha256] = data


class JsonFileSecCache:
    """A JSON index and content-addressed body files under ``root`` (created ``0700``)."""

    def __init__(self, root: Path) -> None:
        self._root = Path(root)
        self._bodies = self._root / _BODIES
        self._bodies.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._lock = threading.Lock()

    def __repr__(self) -> str:
        return "JsonFileSecCache()"

    def _load(self) -> dict[str, CacheEntry]:
        path = self._root / _INDEX_NAME
        entries: dict[str, CacheEntry] = {}
        try:
            if path.stat().st_size > _MAX_INDEX_BYTES:
                return entries
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return entries  # a missing or unreadable index is an empty cache
        if not isinstance(raw, dict):
            return entries
        for url, data in raw.items():
            try:
                entries[str(url)] = CacheEntry.from_json(data)
            except (KeyError, TypeError, ValueError):
                continue
        return entries

    def _save(self, entries: dict[str, CacheEntry]) -> None:
        payload = json.dumps({url: e.to_json() for url, e in entries.items()}, sort_keys=True)
        handle, temp = tempfile.mkstemp(dir=self._root, prefix=".index-", suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                stream.write(payload)
            os.replace(temp, self._root / _INDEX_NAME)
        except BaseException:
            Path(temp).unlink(missing_ok=True)
            raise

    def _body_path(self, sha256: str) -> Path:
        if not _SHA256.fullmatch(sha256):
            raise ValueError("cache bodies are addressed by SHA-256")
        return self._bodies / sha256

    def get(self, url: str) -> CacheEntry | None:
        with self._lock:
            return self._load().get(url)

    def open_body(self, entry: CacheEntry) -> BinaryIO | None:
        try:
            return self._body_path(entry.sha256).open("rb")
        except (OSError, ValueError):
            return None

    def store(self, entry: CacheEntry, body: Path) -> None:
        target = self._body_path(entry.sha256)
        with self._lock:
            if not target.exists():
                handle, temp = tempfile.mkstemp(dir=self._bodies, prefix=".body-", suffix=".tmp")
                try:
                    with os.fdopen(handle, "wb") as out, body.open("rb") as src:
                        shutil.copyfileobj(src, out)
                    os.replace(temp, target)
                except BaseException:
                    Path(temp).unlink(missing_ok=True)
                    raise
            entries = self._load()
            entries[entry.url] = entry
            self._save(entries)

    def touch(self, url: str, validated_at: datetime) -> CacheEntry | None:
        with self._lock:
            entries = self._load()
            entry = entries.get(url)
            if entry is None:
                return None
            entries[url] = replace(entry, validated_at=validated_at)
            self._save(entries)
            return entries[url]

    def forget(self, url: str) -> None:
        with self._lock:
            entries = self._load()
            if entries.pop(url, None) is not None:
                self._save(entries)


__all__ = [
    "COMPANYFACTS_TTL",
    "PAGE_IMMUTABLE_AFTER",
    "SUBMISSIONS_PAGE_TTL",
    "SUBMISSIONS_TTL",
    "CacheEntry",
    "InMemorySecCache",
    "JsonFileSecCache",
    "SecCache",
]
