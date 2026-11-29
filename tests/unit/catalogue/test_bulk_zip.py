"""The streaming census-ZIP reader matches zipfile, handles ZIP64 and refuses corrupt entries."""

from __future__ import annotations

import io
import zipfile

import pytest

from cii.catalogue.bulk_zip import iter_entries, read_entry


def _archive(entries: dict[str, bytes], *, compression: int = zipfile.ZIP_DEFLATED) -> io.BytesIO:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=compression) as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    buffer.seek(0)
    return buffer


@pytest.mark.parametrize("compression", [zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED])
def test_entries_and_contents_match_zipfile(compression: int) -> None:
    contents = {f"CIK{n:010d}.json": (b'{"sic":"2821"}' * (n + 1)) for n in range(5)}
    contents["CIK0000000001-submissions-001.json"] = b"{}"
    buffer = _archive(contents, compression=compression)
    entries = list(iter_entries(buffer))
    assert [e.name for e in entries] == list(contents)
    assert {e.name: read_entry(buffer, e) for e in entries} == contents


def test_a_zip64_directory_with_more_than_65535_entries_is_read() -> None:
    # SEC's census ZIP has ~1M entries, so its end of central directory is the ZIP64 record.
    count = 65_600
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_STORED) as archive:
        for n in range(count):
            archive.writestr(f"e{n}", b"")
        archive.writestr("CIK0001751788.json", b'{"sic":"2821"}')
    buffer.seek(0)
    entries = list(iter_entries(buffer))
    assert len(entries) == count + 1
    assert read_entry(buffer, entries[-1]) == b'{"sic":"2821"}'


def test_a_corrupt_entry_is_refused_not_guessed() -> None:
    buffer = _archive({"CIK0000000001.json": b"x" * 2000}, compression=zipfile.ZIP_STORED)
    entry = next(iter_entries(buffer))
    data = bytearray(buffer.getvalue())
    start = data.index(b"x" * 10)
    data[start] = ord("y")  # flip one byte of the stored content
    with pytest.raises(ValueError, match="CRC-32"):
        read_entry(io.BytesIO(bytes(data)), entry)


def test_a_non_zip_file_is_refused() -> None:
    with pytest.raises(ValueError, match="not a ZIP"):
        list(iter_entries(io.BytesIO(b"not a zip at all" * 100)))
