"""Safe reader of the SEC bulk ``submissions.zip`` census (ADR-0006 step 1.2-1.4; G §3.6, §4.1).

The reader turns a ZIP file that is already on local disk into one ``CensusRecord`` per filer CIK.
It does no network I/O, no database access and no artifact registration: the discovery service
(``cii.catalogue.discovery``) downloads the ZIP through ``SecClient`` and persists the candidates.

Guarantees

* **Archive checks before any entry is read** (G §3.6, ``config/sec_access_policy.v1.1.yaml``):
  the declared entry count is read from the end-of-central-directory record (ZIP64 aware) and
  capped *before* ``zipfile`` builds its index; the sum of the declared uncompressed sizes is capped
  (20 GiB); a file that is not a ZIP, or a central directory that cannot be read, is refused. An
  archive-level refusal raises ``SecError`` and nothing is yielded.
* **Entry checks**: names must match the allowlist ``^CIK[0-9]{10}(-submissions-[0-9]{3})?\\.json$``
  (assumption A-24); absolute paths, ``..`` segments, backslashes, drive letters and NUL bytes are
  counted as unsafe; directories and any other name are counted as unexpected. Every entry is
  checked against the per-entry uncompressed cap (50 MB), the compression-ratio cap (200:1), the
  encryption flag and the compression method (stored or deflated only). Entries are streamed from
  the archive into memory with ``ZipFile.open``; nothing is ever extracted to the file system.
* **Only main entries are read** (``CIK##########.json``); page entries are counted, never read.
  Several main entries with one name are duplicates: identical copies (same CRC-32 and size) are
  read once, differing copies make the record ``invalid`` (``duplicate_conflict``).
* **G §4.1 evaluation order per record**: (1) CIK from the entry name; (2) a CIK in
  ``full_parse_ciks`` (known or nominated issuers) is fully parsed; (3) otherwise a bounded scan of
  the first ``sic_scan_bytes`` decompressed bytes extracts the **top-level** ``"sic"`` value (a
  string-aware depth check ignores nested keys); a value accepted by ``is_candidate_sic`` is fully
  parsed, a missing key, an escaped value or a non-string value is fully parsed, anything else is
  skipped. Every candidate is decided on the parsed JSON.
* ``report_buckets``: non-candidates whose scanned SIC falls in these buckets (the discovery
  service passes ``hard_excluded``) are also fully parsed so that the export can list them with
  their rule trace; their status stays ``non_candidate`` and nothing about them is persisted.
* **Complete accounting**: every central-directory entry lands in exactly one bucket of
  ``ArchiveInspection`` and every examined record in exactly one outcome of ``CensusTally``;
  ``reconciliation_checks`` states the identities that must hold and whether they do.

Not done here: no eligibility, no identity writes, no decision about missing issuers.
"""

from __future__ import annotations

import hashlib
import json
import re
import struct
import zipfile
import zlib
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Any, Self

from cii.contracts.enums import ErrorCode
from cii.contracts.errors import SecError
from cii.contracts.sec_payloads import SubmissionsDoc

MIB = 1024 * 1024
GIB = 1024 * MIB

ENTRY_NAME_PATTERN = r"^CIK[0-9]{10}(-submissions-[0-9]{3})?\.json$"  # policy validation
_MAIN_ENTRY = re.compile(r"CIK([0-9]{10})\.json")
_PAGE_ENTRY = re.compile(r"CIK([0-9]{10})-submissions-[0-9]{3}\.json")
_ALLOWED_METHODS = frozenset({zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED})
_EOCD = b"PK\x05\x06"
_ZIP64_LOCATOR = b"PK\x06\x07"
_ZIP64_EOCD = b"PK\x06\x06"
_EOCD_SIZE = 22
_ZIP64_LOCATOR_SIZE = 20
_ZIP64_EOCD_SIZE = 56
_MAX_COMMENT = 0xFFFF
_STRUCTURAL = re.compile(rb'["\\{}\[\]]')
_SCAN_VALUE = re.compile(rb'\s*:\s*(?:"((?:[^"\\]|\\.){0,512})"|(null)\b)')
_TOP_KEYS = (b"sic", b"sicDescription")


@dataclass(frozen=True, slots=True)
class BulkZipPolicy:
    """ZIP safety values (``sec_access_policy.v1.1.yaml`` ``size_limits_bytes``; G §3.6).

    ``max_entries`` and ``sic_scan_bytes`` are implementation guards that the sealed policy does
    not name: the first bounds the memory ``zipfile`` spends on the central directory, the second
    the bytes decompressed for the G §4.1 SIC scan of a non-candidate entry.
    """

    max_entry_uncompressed_bytes: int = 50 * MIB
    max_total_uncompressed_bytes: int = 20 * GIB
    max_compression_ratio: int = 200
    max_entries: int = 5_000_000
    sic_scan_bytes: int = 64 * 1024

    def __post_init__(self) -> None:
        values = (
            self.max_entry_uncompressed_bytes,
            self.max_total_uncompressed_bytes,
            self.max_compression_ratio,
            self.max_entries,
            self.sic_scan_bytes,
        )
        if any(isinstance(v, bool) or not isinstance(v, int) or v < 1 for v in values):
            raise ValueError("bulk ZIP limits must be positive integers")

    def as_config(self) -> dict[str, int]:
        return {
            "max_entry_uncompressed_bytes": self.max_entry_uncompressed_bytes,
            "max_total_uncompressed_bytes": self.max_total_uncompressed_bytes,
            "max_compression_ratio": self.max_compression_ratio,
            "max_entries": self.max_entries,
            "sic_scan_bytes": self.sic_scan_bytes,
        }


class SicBucket(StrEnum):
    """Where a record's SEC SIC falls under the discovery rules (descriptive, never a decision)."""

    missing = "missing"
    invalid = "invalid"
    primary_range = "primary_range"
    hard_excluded = "hard_excluded"
    supplemental = "supplemental"
    outside_range = "outside_range"


class RecordStatus(StrEnum):
    candidate = "candidate"
    non_candidate = "non_candidate"
    invalid = "invalid"


def sic_bucket(
    sic: str | None,
    *,
    sic_from: int,
    sic_to: int,
    hard_exclusions: frozenset[str],
    supplemental: frozenset[str],
) -> SicBucket:
    if sic is None or sic == "":
        return SicBucket.missing
    if len(sic) != 4 or not sic.isascii() or not sic.isdigit():
        return SicBucket.invalid
    if sic in hard_exclusions:
        return SicBucket.hard_excluded
    if sic_from <= int(sic) <= sic_to:
        return SicBucket.primary_range
    if sic in supplemental:
        return SicBucket.supplemental
    return SicBucket.outside_range


# --- archive inspection -------------------------------------------------------------------------


@dataclass
class ArchiveInspection:
    """Counts over the central directory (every entry in exactly one name bucket)."""

    declared_entries: int = 0
    entries_total: int = 0
    main_entries: int = 0
    page_entries: int = 0
    unexpected_entries: int = 0
    unsafe_name_entries: int = 0
    declared_uncompressed_bytes: int = 0
    declared_compressed_bytes: int = 0
    entries_over_size_cap: int = 0
    entries_over_ratio_cap: int = 0
    entries_encrypted: int = 0
    entries_unsupported_compression: int = 0
    duplicate_extra_entries: int = 0
    duplicate_conflicting_ciks: int = 0
    invalid_cik_entries: int = 0
    entry_mtime_min: str | None = None
    entry_mtime_max: str | None = None
    unexpected_samples: list[str] = field(default_factory=list)

    def as_counts(self) -> dict[str, int]:
        return {
            "archive_declared_entries": self.declared_entries,
            "archive_entries_total": self.entries_total,
            "archive_main_entries": self.main_entries,
            "archive_page_entries": self.page_entries,
            "archive_unexpected_entries": self.unexpected_entries,
            "archive_unsafe_name_entries": self.unsafe_name_entries,
            "archive_entries_over_size_cap": self.entries_over_size_cap,
            "archive_entries_over_ratio_cap": self.entries_over_ratio_cap,
            "archive_entries_encrypted": self.entries_encrypted,
            "archive_entries_unsupported_compression": self.entries_unsupported_compression,
            "archive_duplicate_extra_entries": self.duplicate_extra_entries,
            "archive_duplicate_conflicting_ciks": self.duplicate_conflicting_ciks,
            "archive_invalid_cik_entries": self.invalid_cik_entries,
        }


def _archive_error(code: ErrorCode, failure: str) -> SecError:
    return SecError(
        code,
        retryable=False,
        user_message="The SEC bulk submissions archive was refused.",
        details={"component": "catalogue_bulk", "failure": failure},
    )


def _unsafe_name(name: str) -> bool:
    if not name or "\x00" in name or "\\" in name or name.startswith("/"):
        return True
    if re.match(r"[A-Za-z]:", name):
        return True
    return any(part in ("..", ".") for part in name.split("/"))


def declared_entry_count(path: Path) -> int | None:
    """Total entries from the (ZIP64) end-of-central-directory record; ``None`` if absent."""
    size = path.stat().st_size
    if size < _EOCD_SIZE:
        return None
    window = min(size, _EOCD_SIZE + _MAX_COMMENT)
    with path.open("rb") as handle:
        handle.seek(size - window)
        tail = handle.read(window)
        position = tail.rfind(_EOCD)
        if position < 0 or len(tail) - position < _EOCD_SIZE:
            return None
        fields = struct.unpack("<4s4H2LH", tail[position : position + _EOCD_SIZE])
        total, cd_size, cd_offset = fields[4], fields[5], fields[6]
        if total != 0xFFFF and cd_size != 0xFFFFFFFF and cd_offset != 0xFFFFFFFF:
            return int(total)
        locator_at = size - window + position - _ZIP64_LOCATOR_SIZE
        if locator_at < 0:
            return None
        handle.seek(locator_at)
        locator = handle.read(_ZIP64_LOCATOR_SIZE)
        if len(locator) != _ZIP64_LOCATOR_SIZE or locator[:4] != _ZIP64_LOCATOR:
            return None
        zip64_offset = struct.unpack("<4sLQL", locator)[2]
        if zip64_offset + _ZIP64_EOCD_SIZE > size:
            return None
        handle.seek(zip64_offset)
        record = handle.read(_ZIP64_EOCD_SIZE)
        if len(record) != _ZIP64_EOCD_SIZE or record[:4] != _ZIP64_EOCD:
            return None
        return int(struct.unpack("<4sQ2H2L4Q", record)[7])


@dataclass(frozen=True)
class _MainGroup:
    cik: str
    infos: tuple[zipfile.ZipInfo, ...]


def _mtime(info: zipfile.ZipInfo) -> str | None:
    try:
        return datetime(*info.date_time).isoformat()
    except ValueError:
        return None


def _entry_violation(info: zipfile.ZipInfo, policy: BulkZipPolicy) -> str | None:
    if info.flag_bits & 0x1:
        return "encrypted"
    if info.compress_type not in _ALLOWED_METHODS:
        return "unsupported_compression"
    if info.file_size > policy.max_entry_uncompressed_bytes:
        return "entry_too_large"
    if info.file_size > policy.max_compression_ratio * max(info.compress_size, 1):
        return "compression_ratio"
    return None


def inspect_archive(
    zf: zipfile.ZipFile, policy: BulkZipPolicy, *, declared_entries: int
) -> tuple[ArchiveInspection, list[_MainGroup]]:
    inspection = ArchiveInspection(declared_entries=declared_entries)
    groups: dict[str, list[zipfile.ZipInfo]] = {}
    mtimes: list[str] = []
    violations = Counter[str]()
    for info in zf.infolist():
        inspection.entries_total += 1
        inspection.declared_uncompressed_bytes += info.file_size
        inspection.declared_compressed_bytes += info.compress_size
        name = info.filename
        violation = _entry_violation(info, policy)
        if violation is not None:
            violations[violation] += 1
        stamp = _mtime(info)
        if stamp is not None:
            mtimes.append(stamp)
        if _unsafe_name(name):
            inspection.unsafe_name_entries += 1
            if len(inspection.unexpected_samples) < 20:
                inspection.unexpected_samples.append(repr(name)[:120])
            continue
        main = _MAIN_ENTRY.fullmatch(name)
        if main is not None:
            inspection.main_entries += 1
            groups.setdefault(main.group(1), []).append(info)
        elif _PAGE_ENTRY.fullmatch(name) is not None:
            inspection.page_entries += 1
        else:
            inspection.unexpected_entries += 1
            if len(inspection.unexpected_samples) < 20:
                inspection.unexpected_samples.append(repr(name)[:120])
    inspection.entries_over_size_cap = violations["entry_too_large"]
    inspection.entries_over_ratio_cap = violations["compression_ratio"]
    inspection.entries_encrypted = violations["encrypted"]
    inspection.entries_unsupported_compression = violations["unsupported_compression"]
    if mtimes:
        inspection.entry_mtime_min, inspection.entry_mtime_max = min(mtimes), max(mtimes)
    ordered: list[_MainGroup] = []
    for cik in sorted(groups):
        infos = groups[cik]
        inspection.duplicate_extra_entries += len(infos) - 1
        if int(cik) == 0:
            inspection.invalid_cik_entries += len(infos)
            inspection.duplicate_extra_entries -= len(infos) - 1
            continue
        if len({(i.CRC, i.file_size) for i in infos}) > 1:
            inspection.duplicate_conflicting_ciks += 1
        ordered.append(_MainGroup(cik=cik, infos=tuple(infos)))
    return inspection, ordered


# --- record scanning ----------------------------------------------------------------------------


@dataclass(frozen=True)
class ParsedEntry:
    """A fully parsed main entry: the exact decompressed bytes and their validated model."""

    entry_name: str
    raw: bytes
    sha256: str
    doc: SubmissionsDoc


@dataclass(frozen=True)
class CensusRecord:
    cik: str
    entry_name: str
    status: RecordStatus
    sic: str | None
    bucket: SicBucket | None
    decided_by: str  # scan | parse | inspection
    invalid_reason: str | None = None
    parsed: ParsedEntry | None = None


def _reject_constant(_value: str) -> Any:
    raise ValueError("non-finite JSON number")


def top_level_strings(prefix: bytes) -> dict[bytes, bytes | None]:
    """Top-level ``"sic"``/``"sicDescription"`` values in a JSON prefix (string-aware depth).

    A key maps to its raw string body (escapes not decoded), to ``None`` for JSON ``null``, or is
    absent when it was not found at depth 1, its value is not a plain string, or the prefix ends.
    """
    found: dict[bytes, bytes | None] = {}
    depth = 0
    in_string = False
    string_start = -1
    skip_to = 0
    for match in _STRUCTURAL.finditer(prefix):
        index = match.start()
        if index < skip_to:
            continue
        char = prefix[index : index + 1]
        if in_string:
            if char == b"\\":
                skip_to = index + 2
            elif char == b'"':
                in_string = False
                if depth == 1:
                    key = prefix[string_start + 1 : index]
                    if key in _TOP_KEYS and key not in found:
                        value = _SCAN_VALUE.match(prefix, index + 1)
                        if value is not None:
                            body = value.group(1)
                            found[key] = None if value.group(2) is not None else body
                            skip_to = value.end()
                        if len(found) == len(_TOP_KEYS):
                            return found
            continue
        if char == b'"':
            in_string = True
            string_start = index
        elif char in (b"{", b"["):
            depth += 1
        elif char in (b"}", b"]"):
            depth -= 1
    return found


@dataclass
class CensusTally:
    """Outcome counts over examined records (each record in exactly one outcome)."""

    records_examined: int = 0
    valid_records: int = 0
    invalid_records: int = 0
    decided_by_scan: int = 0
    decided_by_parse: int = 0
    candidates: int = 0
    buckets: Counter[str] = field(default_factory=Counter)
    candidate_buckets: Counter[str] = field(default_factory=Counter)
    candidate_reasons: Counter[str] = field(default_factory=Counter)
    invalid_reasons: Counter[str] = field(default_factory=Counter)
    by_sic_all: Counter[str] = field(default_factory=Counter)
    sic_descriptions: dict[str, Counter[str]] = field(default_factory=dict)
    valid_ciks: set[str] = field(default_factory=set)
    invalid_entries: list[tuple[str, str]] = field(default_factory=list)  # (cik, reason)

    def note_description(self, sic: str | None, description: str | None) -> None:
        if sic and description:
            self.sic_descriptions.setdefault(sic, Counter())[description] += 1

    def description_of(self, sic: str) -> str | None:
        seen = self.sic_descriptions.get(sic)
        if not seen:
            return None
        return min(seen.items(), key=lambda item: (-item[1], item[0]))[0]


class BulkCensusReader:
    """Iterates the census records of one ZIP on disk (see the module docstring)."""

    def __init__(
        self,
        path: Path,
        *,
        policy: BulkZipPolicy,
        full_parse_ciks: frozenset[str],
        is_candidate_sic: Callable[[str | None], bool],
        bucket_of: Callable[[str | None], SicBucket],
        report_buckets: frozenset[SicBucket] = frozenset(),
    ) -> None:
        self._path = Path(path)
        self._report_buckets = report_buckets
        self._policy = policy
        self._full = full_parse_ciks
        self._is_candidate_sic = is_candidate_sic
        self._bucket = bucket_of
        self.tally = CensusTally()
        self.inspection = ArchiveInspection()
        self._zip: zipfile.ZipFile | None = None
        self._groups: list[_MainGroup] = []

    def open(self) -> ArchiveInspection:
        """Run every archive-level check; raise ``SecError`` and leave nothing open on refusal."""
        declared: int | None = None
        failure: str | None = None
        try:
            declared = declared_entry_count(self._path)
        except OSError:
            failure = "bulk_zip_unreadable"
        if failure is None and declared is None:
            failure = "bulk_zip_not_a_zip"
        if failure is not None:
            raise _archive_error(ErrorCode.SEC_SCHEMA_MISMATCH, failure)
        assert declared is not None
        if declared > self._policy.max_entries:
            raise _archive_error(ErrorCode.SEC_TOO_LARGE, "bulk_zip_entry_count")
        archive: zipfile.ZipFile | None = None
        try:
            archive = zipfile.ZipFile(self._path)
        except (zipfile.BadZipFile, OSError, ValueError, EOFError, NotImplementedError):
            archive = None
        if archive is None:
            raise _archive_error(ErrorCode.SEC_SCHEMA_MISMATCH, "bulk_zip_central_directory")
        inspection, groups = inspect_archive(archive, self._policy, declared_entries=declared)
        refusal: SecError | None = None
        if inspection.entries_total != declared:
            refusal = _archive_error(ErrorCode.SEC_SCHEMA_MISMATCH, "bulk_zip_entry_count_mismatch")
        elif inspection.declared_uncompressed_bytes > self._policy.max_total_uncompressed_bytes:
            refusal = _archive_error(ErrorCode.SEC_TOO_LARGE, "bulk_zip_total_uncompressed")
        elif inspection.main_entries == 0:
            # A-24 (entry naming) does not hold: stop instead of guessing (assumption register).
            refusal = _archive_error(ErrorCode.SEC_SCHEMA_MISMATCH, "bulk_zip_entry_naming")
        if refusal is not None:
            archive.close()
            raise refusal
        self._zip, self._groups, self.inspection = archive, groups, inspection
        return inspection

    def close(self) -> None:
        if self._zip is not None:
            self._zip.close()
            self._zip = None

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def records(self) -> Iterator[CensusRecord]:
        """One record per distinct, valid-named CIK, in ascending CIK order."""
        assert self._zip is not None, "open() first"
        for group in self._groups:
            record = self._record(self._zip, group)
            self._count(record)
            yield record

    # --- internals --------------------------------------------------------------------------

    def _invalid(self, group: _MainGroup, reason: str) -> CensusRecord:
        return CensusRecord(
            cik=group.cik,
            entry_name=group.infos[0].filename,
            status=RecordStatus.invalid,
            sic=None,
            bucket=None,
            decided_by="inspection",
            invalid_reason=reason,
        )

    def _record(self, archive: zipfile.ZipFile, group: _MainGroup) -> CensusRecord:
        info = group.infos[0]
        if len({(i.CRC, i.file_size) for i in group.infos}) > 1:
            return self._invalid(group, "duplicate_conflict")
        violation = _entry_violation(info, self._policy)
        if violation is not None:
            return self._invalid(group, f"entry_{violation}")
        head: bytes | None = None
        data: bytes | None = None
        read_failure: str | None = None
        decided_scan: tuple[str | None, str | None] | None = None
        try:
            with archive.open(info) as handle:
                if group.cik in self._full:
                    data = handle.read(self._policy.max_entry_uncompressed_bytes + 1)
                else:
                    head = handle.read(self._policy.sic_scan_bytes)
                    decided_scan = self._scan(head)
                    report = decided_scan is not None and (
                        self._bucket(decided_scan[0]) in self._report_buckets
                    )
                    if decided_scan is None or report:
                        # Parse: undecided by the scan, or a non-candidate kept for reporting only.
                        decided_scan = None
                        rest = handle.read(self._policy.max_entry_uncompressed_bytes + 1)
                        data = head + rest
        except (zipfile.BadZipFile, OSError, EOFError, zlib.error, ValueError, RuntimeError):
            read_failure = "entry_unreadable"
        except NotImplementedError:
            read_failure = "entry_unsupported_compression"
        if read_failure is not None:
            return self._invalid(group, read_failure)
        if decided_scan is not None:
            sic, description = decided_scan
            self.tally.note_description(sic, description)
            return CensusRecord(
                cik=group.cik,
                entry_name=info.filename,
                status=RecordStatus.non_candidate,
                sic=sic,
                bucket=self._bucket(sic),
                decided_by="scan",
            )
        assert data is not None
        return self._parse(group, data)

    def _scan(self, head: bytes) -> tuple[str | None, str | None] | None:
        """``(sic, description)`` when the scan decides "not a candidate"; else ``None``."""
        found = top_level_strings(head)
        if b"sic" not in found:
            return None  # no top-level key in the window: parse fully (G §4.1)
        raw = found[b"sic"]
        if raw is not None and b"\\" in raw:
            return None
        sic = raw.decode("utf-8", "replace") if raw is not None else None
        sic = sic or None
        if self._is_candidate_sic(sic):
            return None
        desc_raw = found.get(b"sicDescription")
        description = (
            desc_raw.decode("utf-8", "replace").strip() or None
            if desc_raw is not None and b"\\" not in desc_raw
            else None
        )
        return sic, description

    def _parse(self, group: _MainGroup, data: bytes) -> CensusRecord:
        entry_name = group.infos[0].filename
        if len(data) > self._policy.max_entry_uncompressed_bytes:
            return self._invalid(group, "entry_entry_too_large")
        document: Any = None
        doc: SubmissionsDoc | None = None
        reason: str | None = None
        try:
            document = json.loads(data, parse_float=Decimal, parse_constant=_reject_constant)
        except (ValueError, RecursionError):
            reason = "json_invalid"
        if reason is None:
            try:
                doc = SubmissionsDoc.model_validate(document)
            except (ValueError, RecursionError):  # pydantic ValidationError is a ValueError
                reason = "schema_invalid"
        if reason is None and doc is not None and doc.cik != group.cik:
            reason = "cik_mismatch"
        if reason is not None or doc is None:
            return self._invalid(group, reason or "schema_invalid")
        sic = doc.sic.strip() if doc.sic else None
        sic = sic or None
        self.tally.note_description(sic, doc.sicDescription.strip() if doc.sicDescription else None)
        candidate = group.cik in self._full or self._is_candidate_sic(sic)
        return CensusRecord(
            cik=group.cik,
            entry_name=entry_name,
            status=RecordStatus.candidate if candidate else RecordStatus.non_candidate,
            sic=sic,
            bucket=self._bucket(sic),
            decided_by="parse",
            parsed=ParsedEntry(
                entry_name=entry_name,
                raw=data,
                sha256=hashlib.sha256(data).hexdigest(),
                doc=doc,
            ),
        )

    def _count(self, record: CensusRecord) -> None:
        tally = self.tally
        tally.records_examined += 1
        if record.status is RecordStatus.invalid:
            tally.invalid_records += 1
            reason = record.invalid_reason or "unknown"
            tally.invalid_reasons[reason] += 1
            tally.invalid_entries.append((record.cik, reason))
            return
        tally.valid_records += 1
        tally.valid_ciks.add(record.cik)
        if record.decided_by == "scan":
            tally.decided_by_scan += 1
        else:
            tally.decided_by_parse += 1
        bucket = record.bucket or SicBucket.missing
        tally.buckets[bucket.value] += 1
        key = record.sic if bucket not in (SicBucket.missing, SicBucket.invalid) else bucket.value
        tally.by_sic_all[key or bucket.value] += 1
        if record.status is RecordStatus.candidate:
            tally.candidates += 1
            tally.candidate_buckets[bucket.value] += 1


def reconciliation_checks(
    inspection: ArchiveInspection, tally: CensusTally
) -> list[dict[str, object]]:
    """The accounting identities of a census and whether each holds (nothing is assumed)."""
    bucket_sum = sum(tally.buckets.values())
    checks: list[tuple[str, int, int]] = [
        (
            "entries_total == main + page + unexpected + unsafe_name",
            inspection.entries_total,
            inspection.main_entries
            + inspection.page_entries
            + inspection.unexpected_entries
            + inspection.unsafe_name_entries,
        ),
        (
            "main_entries == duplicate_extra + invalid_cik + records_examined",
            inspection.main_entries,
            inspection.duplicate_extra_entries
            + inspection.invalid_cik_entries
            + tally.records_examined,
        ),
        (
            "records_examined == valid_records + invalid_records",
            tally.records_examined,
            tally.valid_records + tally.invalid_records,
        ),
        ("valid_records == sum(sic buckets)", tally.valid_records, bucket_sum),
        ("unique_valid_ciks == valid_records", len(tally.valid_ciks), tally.valid_records),
        (
            "valid_records == decided_by_scan + decided_by_parse",
            tally.valid_records,
            tally.decided_by_scan + tally.decided_by_parse,
        ),
        (
            "candidates == sum(candidate buckets)",
            tally.candidates,
            sum(tally.candidate_buckets.values()),
        ),
    ]
    return [
        {"identity": name, "left": left, "right": right, "holds": left == right}
        for name, left, right in checks
    ]


__all__ = [
    "ENTRY_NAME_PATTERN",
    "ArchiveInspection",
    "BulkCensusReader",
    "BulkZipPolicy",
    "CensusRecord",
    "CensusTally",
    "ParsedEntry",
    "RecordStatus",
    "SicBucket",
    "declared_entry_count",
    "inspect_archive",
    "reconciliation_checks",
    "sic_bucket",
    "top_level_strings",
]
