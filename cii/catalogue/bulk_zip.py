"""Streaming reader for SEC's bulk ``submissions.zip`` (ADR-0006 census) in bounded memory.

``zipfile.ZipFile`` parses the whole central directory into ``ZipInfo`` objects when it opens an
archive. SEC's census ZIP has about one million entries; opening it costs ~790 MB (measured on
2026-11-28), more than the 512 MB of the hosting instance. This reader walks the central directory
one record at a time and reads only the entries the caller asks for, so memory stays at a few
megabytes regardless of the entry count.

Supported: the PKZIP format as SEC produces it -- stored (0) and deflate (8) entries, ZIP64 end of
central directory, ZIP64 extra fields. Every entry read is checked against its CRC-32 and declared
uncompressed size; encrypted, multi-disk or other compression methods are refused (``ValueError``),
never guessed.
"""

from __future__ import annotations

import struct
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from typing import BinaryIO

_EOCD = b"PK\x05\x06"
_ZIP64_LOCATOR = b"PK\x06\x07"
_ZIP64_EOCD = b"PK\x06\x06"
_CENTRAL = b"PK\x01\x02"
_LOCAL = b"PK\x03\x04"
_EOCD_SEARCH = 65_535 + 22  # maximum comment length + fixed record
_MAX_32 = 0xFFFFFFFF
_STORED, _DEFLATED = 0, 8
_ENCRYPTED_FLAG = 0x1


@dataclass(frozen=True, slots=True)
class ZipEntry:
    name: str
    method: int
    flags: int
    crc32: int
    compressed_size: int
    file_size: int
    local_header_offset: int

    @property
    def ratio(self) -> float:
        return self.file_size / self.compressed_size if self.compressed_size else 0.0


def _directory_location(handle: BinaryIO) -> tuple[int, int, int]:
    """``(entry count, central directory size, central directory offset)``."""
    handle.seek(0, 2)
    size = handle.tell()
    window = min(size, _EOCD_SEARCH)
    handle.seek(size - window)
    tail = handle.read(window)
    position = tail.rfind(_EOCD)
    if position < 0:
        raise ValueError("not a ZIP archive: end of central directory not found")
    (_sig, disk, cd_disk, _on_disk, total, cd_size, cd_offset, _comment) = struct.unpack(
        "<4sHHHHIIH", tail[position : position + 22]
    )
    if disk or cd_disk:
        raise ValueError("multi-disk ZIP archives are not supported")
    if total == 0xFFFF or cd_size == _MAX_32 or cd_offset == _MAX_32:
        locator_at = size - window + position - 20
        handle.seek(locator_at)
        locator = handle.read(20)
        if locator[:4] != _ZIP64_LOCATOR:
            raise ValueError("ZIP64 end of central directory locator not found")
        (zip64_offset,) = struct.unpack("<Q", locator[8:16])
        handle.seek(zip64_offset)
        record = handle.read(56)
        if record[:4] != _ZIP64_EOCD:
            raise ValueError("ZIP64 end of central directory not found")
        total, cd_size, cd_offset = struct.unpack("<QQQ", record[32:56])
    return total, cd_size, cd_offset


def _zip64_values(extra: bytes, wanted: list[str]) -> dict[str, int]:
    """Values of the ZIP64 extra field (id 0x0001), in the order the 0xFFFFFFFF fields appear."""
    offset = 0
    while offset + 4 <= len(extra):
        header_id, length = struct.unpack("<HH", extra[offset : offset + 4])
        body = extra[offset + 4 : offset + 4 + length]
        if header_id == 0x0001:
            values = struct.unpack(f"<{len(body) // 8}Q", body[: (len(body) // 8) * 8])
            return dict(zip(wanted, values, strict=False))
        offset += 4 + length
    return {}


def iter_entries(handle: BinaryIO) -> Iterator[ZipEntry]:
    """Every central-directory entry, one at a time (the directory is never held in memory)."""
    total, cd_size, cd_offset = _directory_location(handle)
    handle.seek(cd_offset)
    end = cd_offset + cd_size
    position = cd_offset
    for _ in range(total):
        handle.seek(position)
        fixed = handle.read(46)
        if len(fixed) < 46 or fixed[:4] != _CENTRAL:
            raise ValueError("corrupt central directory")
        (
            flags,
            method,
            crc,
            csize,
            usize,
            name_len,
            extra_len,
            comment_len,
            disk_start,
            offset,
        ) = struct.unpack("<8xHH4xIIIHHHH6xI", fixed)
        name_bytes = handle.read(name_len)
        extra = handle.read(extra_len)
        position += 46 + name_len + extra_len + comment_len
        if position > end:
            raise ValueError("central directory overruns its declared size")
        wanted = [
            label
            for label, value in (("usize", usize), ("csize", csize), ("offset", offset))
            if value == _MAX_32
        ]
        if wanted:
            values = _zip64_values(extra, wanted)
            usize = values.get("usize", usize)
            csize = values.get("csize", csize)
            offset = values.get("offset", offset)
        if disk_start:
            raise ValueError("multi-disk ZIP archives are not supported")
        yield ZipEntry(
            name=name_bytes.decode("utf-8" if flags & 0x800 else "cp437"),
            method=method,
            flags=flags,
            crc32=crc,
            compressed_size=csize,
            file_size=usize,
            local_header_offset=offset,
        )


def read_entry(handle: BinaryIO, entry: ZipEntry) -> bytes:
    """The uncompressed bytes of ``entry``, verified against its size and CRC-32."""
    if entry.flags & _ENCRYPTED_FLAG:
        raise ValueError("encrypted ZIP entries are not supported")
    handle.seek(entry.local_header_offset)
    local = handle.read(30)
    if len(local) < 30 or local[:4] != _LOCAL:
        raise ValueError("corrupt local file header")
    name_len, extra_len = struct.unpack("<HH", local[26:30])
    handle.seek(entry.local_header_offset + 30 + name_len + extra_len)
    raw = handle.read(entry.compressed_size)
    if len(raw) != entry.compressed_size:
        raise ValueError("truncated ZIP entry")
    if entry.method == _STORED:
        data = raw
    elif entry.method == _DEFLATED:
        inflater = zlib.decompressobj(-15)
        data = inflater.decompress(raw, entry.file_size + 1)
        if inflater.unconsumed_tail or len(data) > entry.file_size:
            raise ValueError("ZIP entry inflates beyond its declared size")
    else:
        raise ValueError(f"unsupported ZIP compression method {entry.method}")
    if len(data) != entry.file_size or zlib.crc32(data) != entry.crc32:
        raise ValueError("ZIP entry fails its size or CRC-32 check")
    return data


__all__ = ["ZipEntry", "iter_entries", "read_entry"]
