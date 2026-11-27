"""G §3.6 controls on the SEC bulk ``submissions.zip`` (ADR-0006 "Security tests").

Entry-name validation, per-entry and total uncompressed caps, the compression-ratio cap, the entry
count cap, encryption, compression method, duplicates, corruption, and "never extracted to the file
system". Every archive is synthetic.
"""

from __future__ import annotations

import io
import zipfile
from functools import partial
from pathlib import Path

import pytest

import cii.catalogue.bulk as bulk_module
from cii.catalogue.bulk import (
    BulkCensusReader,
    BulkZipPolicy,
    RecordStatus,
    reconciliation_checks,
    sic_bucket,
)
from cii.contracts.enums import ErrorCode
from cii.contracts.errors import SecError
from tests.fakes.bulk_zip import BulkZipBuilder, main_entry_bytes, scik, standard_census
from tests.unit.catalogue.support import ELIGIBILITY_RULES as RULES

BUCKET = partial(
    sic_bucket,
    sic_from=RULES.sic_from,
    sic_to=RULES.sic_to,
    hard_exclusions=RULES.hard_exclusions,
    supplemental=RULES.supplemental_sics,
)


def _reader(path: Path, policy: BulkZipPolicy | None = None) -> BulkCensusReader:
    return BulkCensusReader(
        path,
        policy=policy or BulkZipPolicy(),
        full_parse_ciks=frozenset(),
        is_candidate_sic=RULES.is_discovery_candidate,
        bucket_of=BUCKET,
    )


def _zip(tmp_path: Path, builder: BulkZipBuilder) -> Path:
    path = tmp_path / "census.zip"
    path.write_bytes(builder.build())
    return path


def _run(reader: BulkCensusReader) -> list[bulk_module.CensusRecord]:
    reader.open()
    with reader:
        records = list(reader.records())
    assert all(c["holds"] for c in reconciliation_checks(reader.inspection, reader.tally))
    return records


def _refusal(reader: BulkCensusReader) -> SecError:
    with pytest.raises(SecError) as caught:
        reader.open()
    assert caught.value.retryable is False
    assert caught.value.details["component"] == "catalogue_bulk"
    return caught.value


# --- archive-level refusals ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "content", [b"", b"plain text, not a zip", b"PK\x03\x04" + b"\x00" * 40]
)
def test_a_file_that_is_not_a_zip_is_refused(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "x.zip"
    path.write_bytes(content)
    error = _refusal(_reader(path))
    assert error.code is ErrorCode.SEC_SCHEMA_MISMATCH
    assert error.details["failure"] == "bulk_zip_not_a_zip"


def test_a_truncated_archive_is_refused(tmp_path: Path) -> None:
    data = standard_census().build()
    path = tmp_path / "x.zip"
    path.write_bytes(data[: len(data) // 2])
    assert _refusal(_reader(path)).details["failure"] in {
        "bulk_zip_not_a_zip",
        "bulk_zip_central_directory",
    }


def test_the_entry_count_is_capped_before_zipfile_builds_its_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def never(*_args: object, **_kwargs: object) -> zipfile.ZipFile:
        raise AssertionError("zipfile must not index an archive over the entry cap")

    path = _zip(tmp_path, standard_census())
    monkeypatch.setattr(bulk_module.zipfile, "ZipFile", never)
    error = _refusal(_reader(path, BulkZipPolicy(max_entries=5)))
    assert error.code is ErrorCode.SEC_TOO_LARGE
    assert error.details["failure"] == "bulk_zip_entry_count"


def test_the_total_declared_uncompressed_size_is_capped(tmp_path: Path) -> None:
    path = _zip(tmp_path, standard_census())
    with zipfile.ZipFile(path) as archive:
        total = sum(i.file_size for i in archive.infolist())
    error = _refusal(_reader(path, BulkZipPolicy(max_total_uncompressed_bytes=total - 1)))
    assert error.code is ErrorCode.SEC_TOO_LARGE
    assert error.details["failure"] == "bulk_zip_total_uncompressed"


def test_an_archive_without_main_entries_is_refused_instead_of_guessed(tmp_path: Path) -> None:
    builder = BulkZipBuilder().raw("submissions/0000012345.json", b"{}").page(scik(1))
    error = _refusal(_reader(_zip(tmp_path, builder)))
    assert error.details["failure"] == "bulk_zip_entry_naming"  # assumption A-24 failed


# --- entry names --------------------------------------------------------------------------------


def test_unsafe_and_unexpected_names_are_counted_and_never_read(tmp_path: Path) -> None:
    builder = (
        BulkZipBuilder()
        .main(scik(1), sic="2821")
        .raw("../CIK0009991002.json", main_entry_bytes(scik(2), sic="2821"))
        .raw("/CIK0009991003.json", main_entry_bytes(scik(3), sic="2821"))
        .raw("sub\\CIK0009991004.json", b"{}")
        .raw("C:/CIK0009991005.json", b"{}")
        .raw("sub/./CIK0009991006.json", b"{}")
        .raw("README.txt", b"hello")
        .raw("folder/", b"")
        .raw("CIK0009991007.json.tmp", b"{}")
    )
    reader = _reader(_zip(tmp_path, builder))
    records = _run(reader)
    assert [r.cik for r in records] == [scik(1)]
    inspection = reader.inspection
    assert inspection.unsafe_name_entries == 5
    assert inspection.unexpected_entries == 3
    assert inspection.main_entries == 1
    assert len(inspection.unexpected_samples) == 8


def test_nothing_is_written_to_the_file_system(tmp_path: Path) -> None:
    root = tmp_path / "work"
    root.mkdir()
    path = root / "census.zip"
    builder = standard_census().raw("../escape.json", b"{}").raw("/etc/x.json", b"{}")
    path.write_bytes(builder.build())
    before = sorted(p.name for p in tmp_path.rglob("*"))
    _run(_reader(path))
    assert sorted(p.name for p in tmp_path.rglob("*")) == before


# --- entry limits -------------------------------------------------------------------------------


def test_an_entry_over_the_uncompressed_cap_is_an_invalid_record(tmp_path: Path) -> None:
    big = main_entry_bytes(scik(1), sic="2821", name="Synthetic " + "X" * 4000)
    builder = BulkZipBuilder().raw(f"CIK{scik(1)}.json", big).main(scik(2), sic="2821")
    reader = _reader(_zip(tmp_path, builder), BulkZipPolicy(max_entry_uncompressed_bytes=2048))
    records = {r.cik: r for r in _run(reader)}
    assert records[scik(1)].invalid_reason == "entry_entry_too_large"
    assert records[scik(2)].status is RecordStatus.candidate
    assert reader.inspection.entries_over_size_cap == 1


def test_a_compression_bomb_entry_is_an_invalid_record(tmp_path: Path) -> None:
    bomb = b'{"cik": "' + scik(1).encode() + b'", "sic": "2821", "pad": "' + b" " * 2_000_000
    builder = BulkZipBuilder().raw(f"CIK{scik(1)}.json", bomb + b'"}')
    reader = _reader(_zip(tmp_path, builder))
    (record,) = _run(reader)
    assert record.invalid_reason == "entry_compression_ratio"
    assert reader.inspection.entries_over_ratio_cap == 1


def test_an_entry_flagged_as_encrypted_is_refused(tmp_path: Path) -> None:
    name = f"CIK{scik(1)}.json"
    builder = BulkZipBuilder().main(scik(1), sic="2821").encrypted_flag(name)
    reader = _reader(_zip(tmp_path, builder))
    (record,) = _run(reader)
    assert record.invalid_reason == "entry_encrypted"
    assert reader.inspection.entries_encrypted == 1


def test_an_unsupported_compression_method_is_refused(tmp_path: Path) -> None:
    builder = BulkZipBuilder().main(scik(1), sic="2821", compress_type=zipfile.ZIP_BZIP2)
    reader = _reader(_zip(tmp_path, builder))
    (record,) = _run(reader)
    assert record.invalid_reason == "entry_unsupported_compression"


def test_a_stored_entry_is_accepted(tmp_path: Path) -> None:
    builder = BulkZipBuilder().main(scik(1), sic="2821", compress_type=zipfile.ZIP_STORED)
    (record,) = _run(_reader(_zip(tmp_path, builder)))
    assert record.status is RecordStatus.candidate


def test_a_corrupt_candidate_entry_fails_its_crc_check(tmp_path: Path) -> None:
    body = main_entry_bytes(scik(1), sic="2821")
    data = bytearray(
        BulkZipBuilder().main(scik(1), sic="2821", compress_type=zipfile.ZIP_STORED).build()
    )
    offset = bytes(data).find(body)
    data[offset + len(body) // 2] ^= 0x01
    path = tmp_path / "census.zip"
    path.write_bytes(bytes(data))
    (record,) = _run(_reader(path))
    assert record.invalid_reason == "entry_unreadable"  # CRC-32 checked at the end of the read
    assert record.status is RecordStatus.invalid


# --- duplicates and CIK validity ----------------------------------------------------------------


def test_identical_duplicate_entries_are_read_once(tmp_path: Path) -> None:
    builder = BulkZipBuilder().main(scik(1), sic="2821").main(scik(1), sic="2821")
    reader = _reader(_zip(tmp_path, builder))
    (record,) = _run(reader)
    assert record.status is RecordStatus.candidate
    assert reader.inspection.duplicate_extra_entries == 1
    assert reader.inspection.duplicate_conflicting_ciks == 0


def test_conflicting_duplicate_entries_make_the_record_invalid(tmp_path: Path) -> None:
    builder = BulkZipBuilder().main(scik(1), sic="2821").main(scik(1), sic="2851")
    reader = _reader(_zip(tmp_path, builder))
    (record,) = _run(reader)
    assert record.invalid_reason == "duplicate_conflict"
    assert reader.inspection.duplicate_conflicting_ciks == 1


def test_the_all_zero_cik_is_an_invalid_cik_entry(tmp_path: Path) -> None:
    builder = BulkZipBuilder().raw("CIK0000000000.json", b"{}").main(scik(1), sic="2821")
    reader = _reader(_zip(tmp_path, builder))
    records = _run(reader)
    assert [r.cik for r in records] == [scik(1)]
    assert reader.inspection.invalid_cik_entries == 1


def test_the_reader_never_follows_a_path_inside_an_entry(tmp_path: Path) -> None:
    # An entry's JSON naming a file must not be opened: the reader only parses bytes.
    marker = tmp_path / "secret.txt"
    marker.write_text("DO-NOT-LEAK")
    body = main_entry_bytes(scik(1), sic="2821", name=str(marker))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(f"CIK{scik(1)}.json", body)
    path = tmp_path / "census.zip"
    path.write_bytes(buffer.getvalue())
    (record,) = _run(_reader(path))
    assert record.parsed is not None and b"DO-NOT-LEAK" not in record.parsed.raw
