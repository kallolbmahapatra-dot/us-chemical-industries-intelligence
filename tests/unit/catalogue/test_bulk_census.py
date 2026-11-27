"""The bulk census reader (ADR-0006 step 1.2-1.4; G §4.1): scan, parse and complete accounting.

Every archive here is synthetic (``tests/fakes/bulk_zip.py``). ZIP safety refusals (G §3.6) are in
``tests/security/test_bulk_zip_safety.py``.
"""

from __future__ import annotations

import hashlib
import json
import re
import struct
import zipfile
from functools import partial
from pathlib import Path

import pytest
import yaml

from cii.catalogue.bulk import (
    ENTRY_NAME_PATTERN,
    BulkCensusReader,
    BulkZipPolicy,
    CensusRecord,
    RecordStatus,
    SicBucket,
    declared_entry_count,
    reconciliation_checks,
    sic_bucket,
    top_level_strings,
)
from cii.catalogue.rules import REPOSITORY_ROOT
from tests.fakes.bulk_zip import BulkZipBuilder, main_entry_bytes, scik, standard_census
from tests.unit.catalogue.support import ELIGIBILITY_RULES as RULES

BUCKET = partial(
    sic_bucket,
    sic_from=RULES.sic_from,
    sic_to=RULES.sic_to,
    hard_exclusions=RULES.hard_exclusions,
    supplemental=RULES.supplemental_sics,
)


def _write(tmp_path: Path, builder: BulkZipBuilder, name: str = "census.zip") -> Path:
    path = tmp_path / name
    path.write_bytes(builder.build())
    return path


def _reader(
    path: Path,
    *,
    known: frozenset[str] = frozenset(),
    policy: BulkZipPolicy | None = None,
    report: frozenset[SicBucket] = frozenset(),
) -> BulkCensusReader:
    return BulkCensusReader(
        path,
        policy=policy or BulkZipPolicy(),
        full_parse_ciks=known,
        is_candidate_sic=RULES.is_discovery_candidate,
        bucket_of=BUCKET,
        report_buckets=report,
    )


def _records(reader: BulkCensusReader) -> list[CensusRecord]:
    reader.open()
    with reader:
        return list(reader.records())


# --- policy ------------------------------------------------------------------------------------


def test_zip_limits_match_the_sec_access_policy_file() -> None:
    spec = yaml.safe_load(
        (REPOSITORY_ROOT / "config" / "sec_access_policy.v1.1.yaml").read_text(encoding="utf-8")
    )
    limits = spec["size_limits_bytes"]
    policy = BulkZipPolicy()
    assert policy.max_entry_uncompressed_bytes == limits["bulk_zip_entry_uncompressed"]
    assert policy.max_total_uncompressed_bytes == limits["bulk_zip_total_uncompressed"]
    assert policy.max_compression_ratio == limits["bulk_zip_max_compression_ratio"]
    assert ENTRY_NAME_PATTERN == spec["validation"]["bulk_zip_entry"]


@pytest.mark.parametrize(
    ("name", "allowed"),
    [
        ("CIK0000012345.json", True),
        ("CIK0000012345-submissions-001.json", True),
        ("CIK000001234.json", False),
        ("cik0000012345.json", False),
        ("CIK0000012345.json.bak", False),
        ("../CIK0000012345.json", False),
        ("CIK0000012345-submissions-1.json", False),
    ],
)
def test_the_policy_entry_pattern(name: str, allowed: bool) -> None:
    assert (re.fullmatch(ENTRY_NAME_PATTERN.strip("^$"), name) is not None) is allowed


@pytest.mark.parametrize("bad", [0, -1, True, 1.5])
def test_policy_values_must_be_positive_integers(bad: object) -> None:
    with pytest.raises(ValueError):
        BulkZipPolicy(max_entries=bad)  # type: ignore[arg-type]


# --- accounting ---------------------------------------------------------------------------------


def test_a_clean_census_accounts_for_every_entry_and_record(tmp_path: Path) -> None:
    reader = _reader(_write(tmp_path, standard_census()))
    records = _records(reader)
    inspection, tally = reader.inspection, reader.tally
    assert inspection.entries_total == inspection.declared_entries == 11
    assert (inspection.main_entries, inspection.page_entries) == (10, 1)
    assert inspection.unexpected_entries == inspection.unsafe_name_entries == 0
    assert tally.records_examined == tally.valid_records == len(records) == 10
    assert tally.invalid_records == 0
    assert dict(tally.buckets) == {
        "primary_range": 7,
        "hard_excluded": 1,
        "outside_range": 1,
        "missing": 1,
    }
    assert tally.candidates == 7
    assert tally.decided_by_scan == 3 and tally.decided_by_parse == 7
    assert all(check["holds"] for check in reconciliation_checks(inspection, tally))
    assert [r.cik for r in records] == sorted(r.cik for r in records)


def test_non_candidates_are_decided_by_the_scan_without_parsing(tmp_path: Path) -> None:
    records = _records(_reader(_write(tmp_path, standard_census())))
    by_cik = {r.cik: r for r in records}
    bank, individual, pharma = by_cik[scik(5)], by_cik[scik(6)], by_cik[scik(4)]
    assert bank.status is RecordStatus.non_candidate and bank.decided_by == "scan"
    assert bank.parsed is None and bank.bucket is SicBucket.outside_range
    assert individual.bucket is SicBucket.missing and individual.sic is None
    assert pharma.bucket is SicBucket.hard_excluded and pharma.parsed is None


def test_report_buckets_parse_hard_excluded_records_without_making_them_candidates(
    tmp_path: Path,
) -> None:
    reader = _reader(
        _write(tmp_path, standard_census()), report=frozenset({SicBucket.hard_excluded})
    )
    pharma = next(r for r in _records(reader) if r.cik == scik(4))
    assert pharma.status is RecordStatus.non_candidate
    assert pharma.parsed is not None and pharma.parsed.doc.name == "Synthetic Pharma Holdings"
    assert reader.tally.candidates == 7


def test_candidates_carry_the_exact_entry_bytes_and_their_sha256(tmp_path: Path) -> None:
    builder = BulkZipBuilder().main(scik(1), sic="2821")
    expected = main_entry_bytes(scik(1), sic="2821")
    (record,) = _records(_reader(_write(tmp_path, builder)))
    assert record.status is RecordStatus.candidate
    assert record.parsed is not None and record.parsed.raw == expected
    assert record.parsed.sha256 == hashlib.sha256(expected).hexdigest()


def test_known_and_nominated_ciks_are_always_parsed(tmp_path: Path) -> None:
    builder = BulkZipBuilder().main(scik(1), sic="6022").main(scik(2), sic="6022")
    records = _records(_reader(_write(tmp_path, builder), known=frozenset({scik(1)})))
    assert [(r.cik, r.status, r.decided_by) for r in records] == [
        (scik(1), RecordStatus.candidate, "parse"),
        (scik(2), RecordStatus.non_candidate, "scan"),
    ]


def test_sic_buckets_for_missing_invalid_and_odd_values(tmp_path: Path) -> None:
    builder = (
        BulkZipBuilder()
        .main(scik(1), sic=None)
        .main(scik(2), sic="28A1")
        .main(scik(3), sic="02821")
        .main(scik(4), sic="2899")
    )
    records = {r.cik: r for r in _records(_reader(_write(tmp_path, builder)))}
    assert records[scik(1)].bucket is SicBucket.missing
    assert records[scik(2)].bucket is SicBucket.invalid
    assert records[scik(3)].bucket is SicBucket.invalid
    assert records[scik(4)].bucket is SicBucket.primary_range
    assert records[scik(4)].status is RecordStatus.candidate


def test_a_cik_without_leading_zeros_in_the_json_is_normalized(tmp_path: Path) -> None:
    builder = BulkZipBuilder().main(scik(1), sic="2821", cik_without_zeros=True)
    (record,) = _records(_reader(_write(tmp_path, builder)))
    assert record.status is RecordStatus.candidate
    assert record.parsed is not None and record.parsed.doc.cik == scik(1)


def test_sic_descriptions_are_collected_from_the_records(tmp_path: Path) -> None:
    reader = _reader(_write(tmp_path, standard_census()))
    _records(reader)
    assert reader.tally.description_of("2834") == "Pharmaceutical Preparations"
    assert reader.tally.description_of("6022") == "State Commercial Banks"
    assert reader.tally.description_of("2899") is None  # never invented


# --- the scan -----------------------------------------------------------------------------------


def _raw_entry(tmp_path: Path, cik: str, document: str) -> Path:
    return _write(tmp_path, BulkZipBuilder().raw(f"CIK{cik}.json", document.encode()))


@pytest.mark.parametrize(
    ("top_level", "nested", "status"),
    [("6022", "2821", RecordStatus.non_candidate), ("2821", "6022", RecordStatus.candidate)],
)
def test_a_nested_sic_key_never_decides(
    tmp_path: Path, top_level: str, nested: str, status: RecordStatus
) -> None:
    payload = json.loads(main_entry_bytes(scik(1), sic=top_level))
    nested_first = {"addresses": {"business": {"sic": nested}}, **payload}
    (record,) = _records(_reader(_raw_entry(tmp_path, scik(1), json.dumps(nested_first))))
    assert record.status is status and record.sic == top_level


def test_a_sic_key_beyond_the_scan_window_is_decided_on_the_parsed_json(tmp_path: Path) -> None:
    payload = json.loads(main_entry_bytes(scik(1), sic="2821"))
    padded = {"padding": "x" * 300, **payload}
    policy = BulkZipPolicy(sic_scan_bytes=64)
    (record,) = _records(_reader(_raw_entry(tmp_path, scik(1), json.dumps(padded)), policy=policy))
    assert record.decided_by == "parse" and record.status is RecordStatus.candidate


def test_an_escaped_or_non_string_sic_is_parsed(tmp_path: Path) -> None:
    payload = json.loads(main_entry_bytes(scik(1), sic="2821"))
    document = json.dumps(payload).replace('"sic": "2821"', '"sic": "\\u0032821"')
    (record,) = _records(_reader(_raw_entry(tmp_path, scik(1), document)))
    assert record.decided_by == "parse" and record.sic == "2821"


@pytest.mark.parametrize(
    ("prefix", "expected"),
    [
        (
            b'{"cik":"1","sic":"2821","sicDescription":"Plastics"',
            {b"sic": b"2821", b"sicDescription": b"Plastics"},
        ),
        (b'{"sic": null, "x": 1', {b"sic": None}),
        (b'{"name":"a \\"sic\\": 2834","sic":"6022"', {b"sic": b"6022"}),
        (b'{"list":["sic"],"sic":"2810"', {b"sic": b"2810"}),
        (b'{"a":{"sic":"2821"}', {}),
        (b'{"sic": 2821', {}),
        (b'{"sic": "28', {}),
    ],
)
def test_top_level_strings(prefix: bytes, expected: dict[bytes, bytes | None]) -> None:
    assert top_level_strings(prefix) == expected


# --- parse outcomes -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("document", "reason"),
    [
        (b'{"cik": "0009991001", "sic": "2821", ', "json_invalid"),
        (b'{"cik": "0009991001", "sic": "2821"}', "schema_invalid"),
        (b"[1, 2, 3]", "schema_invalid"),
        (b'{"sic": "2821", "x": NaN}', "json_invalid"),
    ],
)
def test_unparseable_candidates_are_invalid_records(
    tmp_path: Path, document: bytes, reason: str
) -> None:
    builder = BulkZipBuilder().raw(f"CIK{scik(1)}.json", document)
    reader = _reader(_write(tmp_path, builder))
    (record,) = _records(reader)
    assert record.status is RecordStatus.invalid and record.invalid_reason == reason
    assert reader.tally.invalid_records == 1 and reader.tally.valid_records == 0
    assert all(c["holds"] for c in reconciliation_checks(reader.inspection, reader.tally))


def test_a_cik_mismatch_between_name_and_json_is_invalid(tmp_path: Path) -> None:
    builder = BulkZipBuilder().raw(f"CIK{scik(2)}.json", main_entry_bytes(scik(1), sic="2821"))
    (record,) = _records(_reader(_write(tmp_path, builder)))
    assert record.invalid_reason == "cik_mismatch"


# --- end-of-central-directory -------------------------------------------------------------------


def test_declared_entry_count_reads_a_plain_eocd(tmp_path: Path) -> None:
    path = _write(tmp_path, standard_census())
    with zipfile.ZipFile(path) as archive:
        assert declared_entry_count(path) == len(archive.infolist())


def test_declared_entry_count_follows_the_zip64_locator(tmp_path: Path) -> None:
    zip64_eocd = struct.pack(
        "<4sQ2H2L4Q", b"PK\x06\x06", 44, 45, 45, 0, 0, 70_000, 70_000, 0, 0
    )
    locator = struct.pack("<4sLQL", b"PK\x06\x07", 0, 0, 1)
    eocd = struct.pack("<4s4H2LH", b"PK\x05\x06", 0, 0, 0xFFFF, 0xFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0)
    path = tmp_path / "zip64.bin"
    path.write_bytes(zip64_eocd + locator + eocd)
    assert declared_entry_count(path) == 70_000


@pytest.mark.parametrize("content", [b"", b"not a zip at all", b"PK\x05\x06short"])
def test_declared_entry_count_is_none_without_an_eocd(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "x.bin"
    path.write_bytes(content)
    assert declared_entry_count(path) is None
