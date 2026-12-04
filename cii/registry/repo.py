"""Registry repositories (conventions §3): Protocols and the in-memory implementations.

Both stores are units of work: ``store.unit()`` yields a unit whose reads and writes form one
transaction — committed when the block ends normally, discarded when it raises. The services in
``filings.py`` / ``artifacts.py`` hold the domain rules and talk only to these Protocols, so the
same conformance suite exercises them over ``InMemory…Store`` (this file) and ``Postgres…Store``
(``repo_pg.py``, SQLAlchemy Core ``text()`` with bound parameters only).

Tables (one writer: this module): ``filing``, ``filing_issuer``, ``filing_header_filer``,
``source_artifact``, ``storage_location``. Read only: ``issuer`` (catalogued CIKs) and, for lineage
counts, ``document_section`` / ``document_chunk``.

In-memory atomicity: a unit works on copies of the dictionaries under a lock and swaps them in on
success. Rows are immutable values, so copying the dictionaries is enough.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Protocol, runtime_checkable
from uuid import UUID

from cii.contracts.enums import (
    ArtifactClass,
    ArtifactStatus,
    ArtifactType,
    StageStatus,
    StorageLocationStatus,
    StorageProvider,
)
from cii.contracts.filing import FilingQuery, SourceArtifact, StorageLocation
from cii.registry.models import (
    FilingIssuerRow,
    FilingRollup,
    FilingRow,
    FilingSlice,
    FormRollup,
    HeaderFilerRow,
    unindexed_processing_of,
)

# --- filings -----------------------------------------------------------------------------------


@runtime_checkable
class FilingUnit(Protocol):
    def get(self, filing_id: UUID, *, for_update: bool = False) -> FilingRow | None: ...

    def get_by_accession(self, accession: str) -> FilingRow | None: ...

    def ids_by_accession(self, accessions: Sequence[str]) -> dict[str, UUID]:
        """``filing_id`` per registered accession, in one statement; unregistered ones are absent."""
        ...

    def insert(self, row: FilingRow) -> None: ...

    def update(self, row: FilingRow) -> None: ...

    def links(self, filing_ids: Sequence[UUID]) -> list[FilingIssuerRow]: ...

    def upsert_link(self, link: FilingIssuerRow) -> None: ...

    # Batched forms of get / insert / update / upsert_link: one statement each, so that a submissions upsert costs
    # a few database round trips instead of four per filing (a GitHub-hosted runner is ~0.24 s from the database).
    def get_many(
        self, filing_ids: Sequence[UUID], *, for_update: bool = False
    ) -> dict[UUID, FilingRow]: ...

    def insert_many(self, rows: Sequence[FilingRow]) -> None: ...

    def update_many(self, rows: Sequence[FilingRow]) -> None: ...

    def upsert_links(self, links: Sequence[FilingIssuerRow]) -> None: ...

    def header_filers(self, filing_ids: Sequence[UUID]) -> list[HeaderFilerRow]: ...

    def replace_header_filers(self, filing_id: UUID, rows: Sequence[HeaderFilerRow]) -> None: ...

    def issuer_ids_by_cik(self, ciks: Sequence[str]) -> dict[str, UUID]: ...

    def issuer_filings(self, issuer_id: UUID) -> list[FilingRow]: ...

    def query(self, q: FilingQuery) -> list[FilingRow]: ...

    def page(self, q: FilingQuery, s: FilingSlice, offset: int, limit: int) -> list[FilingRow]: ...

    def count(self, q: FilingQuery, s: FilingSlice) -> int: ...

    def rollup(self, issuer_ids: Sequence[UUID]) -> FilingRollup: ...


@runtime_checkable
class FilingStore(Protocol):
    def unit(self) -> AbstractContextManager[FilingUnit]: ...


@dataclass
class _FilingState:
    filings: dict[UUID, FilingRow] = field(default_factory=dict)
    links: dict[tuple[UUID, UUID], FilingIssuerRow] = field(default_factory=dict)
    filers: dict[UUID, tuple[HeaderFilerRow, ...]] = field(default_factory=dict)
    issuers: dict[str, UUID] = field(default_factory=dict)

    def copy(self) -> _FilingState:
        return _FilingState(
            dict(self.filings), dict(self.links), dict(self.filers), dict(self.issuers)
        )


def _query_matches(row: FilingRow, q: FilingQuery, issuer_filings: set[UUID] | None) -> bool:
    return not (
        (issuer_filings is not None and row.filing_id not in issuer_filings)
        or (q.form_families is not None and row.form_family not in q.form_families)
        or (q.filing_date_from is not None and row.filing_date < q.filing_date_from)
        or (q.filing_date_to is not None and row.filing_date > q.filing_date_to)
        or (
            q.report_period_from is not None
            and (row.report_date is None or row.report_date < q.report_period_from)
        )
        or (
            q.report_period_to is not None
            and (row.report_date is None or row.report_date > q.report_period_to)
        )
        or (q.only_indexed and row.index_status is not StageStatus.succeeded)
    )


class _InMemoryFilingUnit:
    def __init__(self, state: _FilingState) -> None:
        self._s = state

    def get(self, filing_id: UUID, *, for_update: bool = False) -> FilingRow | None:
        return self._s.filings.get(filing_id)

    def get_by_accession(self, accession: str) -> FilingRow | None:
        return next(
            (row for row in self._s.filings.values() if row.accession_number == accession), None
        )

    def ids_by_accession(self, accessions: Sequence[str]) -> dict[str, UUID]:
        wanted = set(accessions)
        return {
            row.accession_number: row.filing_id
            for row in self._s.filings.values()
            if row.accession_number in wanted
        }

    def insert(self, row: FilingRow) -> None:
        if row.filing_id in self._s.filings:
            raise KeyError("filing exists")
        self._s.filings[row.filing_id] = row

    def update(self, row: FilingRow) -> None:
        if row.filing_id not in self._s.filings:
            raise KeyError("filing missing")
        self._s.filings[row.filing_id] = row

    def links(self, filing_ids: Sequence[UUID]) -> list[FilingIssuerRow]:
        wanted = set(filing_ids)
        return [link for key, link in self._s.links.items() if key[0] in wanted]

    def upsert_link(self, link: FilingIssuerRow) -> None:
        key = (link.filing_id, link.issuer_id)
        existing = self._s.links.get(key)
        if existing is not None:
            link = replace(link, first_seen_at=existing.first_seen_at)
        self._s.links[key] = link
        self._s.issuers.setdefault(link.cik, link.issuer_id)

    def get_many(
        self, filing_ids: Sequence[UUID], *, for_update: bool = False
    ) -> dict[UUID, FilingRow]:
        return {fid: self._s.filings[fid] for fid in filing_ids if fid in self._s.filings}

    def insert_many(self, rows: Sequence[FilingRow]) -> None:
        for row in rows:
            self.insert(row)

    def update_many(self, rows: Sequence[FilingRow]) -> None:
        for row in rows:
            self.update(row)

    def upsert_links(self, links: Sequence[FilingIssuerRow]) -> None:
        for link in links:
            self.upsert_link(link)

    def header_filers(self, filing_ids: Sequence[UUID]) -> list[HeaderFilerRow]:
        return [row for fid in filing_ids for row in self._s.filers.get(fid, ())]

    def replace_header_filers(self, filing_id: UUID, rows: Sequence[HeaderFilerRow]) -> None:
        self._s.filers[filing_id] = tuple(sorted(rows, key=lambda r: r.filer.ordinal))

    def issuer_ids_by_cik(self, ciks: Sequence[str]) -> dict[str, UUID]:
        return {cik: self._s.issuers[cik] for cik in ciks if cik in self._s.issuers}

    def issuer_filings(self, issuer_id: UUID) -> list[FilingRow]:
        ids = {fid for (fid, iid) in self._s.links if iid == issuer_id}
        return [self._s.filings[fid] for fid in ids if fid in self._s.filings]

    def query(self, q: FilingQuery) -> list[FilingRow]:
        issuer_filings: set[UUID] | None = None
        if q.issuer_ids:
            wanted = set(q.issuer_ids)
            issuer_filings = {fid for (fid, iid) in self._s.links if iid in wanted}
        rows = [r for r in self._s.filings.values() if _query_matches(r, q, issuer_filings)]
        rows.sort(key=lambda r: (r.filing_date, r.accession_number), reverse=True)
        return rows[: q.limit] if q.limit is not None else rows

    def _sliced(self, q: FilingQuery, s: FilingSlice) -> list[FilingRow]:
        def keep(r: FilingRow) -> bool:
            requested = r.index_status is not StageStatus.not_requested
            if s.forms is not None and r.form not in s.forms:
                return False
            if s.index_requested is not None and requested != s.index_requested:
                return False
            return (
                s.unindexed_processing is None
                or requested
                or unindexed_processing_of(r.fetch_status, r.parse_status, r.validate_status)
                in s.unindexed_processing
            )

        return [r for r in self.query(q.model_copy(update={"limit": None})) if keep(r)]

    def page(self, q: FilingQuery, s: FilingSlice, offset: int, limit: int) -> list[FilingRow]:
        return self._sliced(q, s)[offset : offset + limit]

    def count(self, q: FilingQuery, s: FilingSlice) -> int:
        return len(self._sliced(q, s))

    def rollup(self, issuer_ids: Sequence[UUID]) -> FilingRollup:
        wanted = set(issuer_ids)
        ciks: dict[UUID, set[str]] = {}
        for (fid, iid), link in self._s.links.items():
            if iid in wanted:
                ciks.setdefault(fid, set()).add(link.cik)
        filings: dict[str, int] = {}
        indexed: dict[str, int] = {}
        form_ciks: dict[str, set[str]] = {}
        parsed: set[str] = set()
        for fid, linked in ciks.items():
            row = self._s.filings.get(fid)
            if row is None:
                continue
            filings[row.form] = filings.get(row.form, 0) + 1
            indexed[row.form] = indexed.get(row.form, 0) + (
                1 if row.index_status is StageStatus.succeeded else 0
            )
            form_ciks.setdefault(row.form, set()).update(linked)
            if row.parse_status is StageStatus.succeeded:
                parsed |= linked
        return FilingRollup(
            forms=tuple(
                FormRollup(form, filings[form], indexed[form], frozenset(form_ciks[form]))
                for form in sorted(filings)
            ),
            parsed_ciks=frozenset(parsed),
        )


class InMemoryFilingStore:
    """Filing tables in memory (unit tests, offline composition)."""

    def __init__(self) -> None:
        self._state = _FilingState()
        self._lock = threading.RLock()

    def register_issuer(self, issuer_id: UUID, cik: str) -> None:
        """Make a CIK "catalogued" (the read side of ``cii.issuer`` for header filers)."""
        with self._lock:
            self._state.issuers[cik] = issuer_id

    @contextmanager
    def _unit(self) -> Iterator[FilingUnit]:
        with self._lock:
            working = self._state.copy()
            yield _InMemoryFilingUnit(working)
            self._state = working

    def unit(self) -> AbstractContextManager[FilingUnit]:
        return self._unit()


# --- artifacts ---------------------------------------------------------------------------------


@runtime_checkable
class ArtifactUnit(Protocol):
    def get(self, artifact_id: UUID) -> SourceArtifact | None:
        """The artifact row (``primary_location`` is always ``None`` here)."""
        ...

    def latest_original_for_url(self, sec_source_url: str) -> SourceArtifact | None: ...

    def insert(self, artifact: SourceArtifact) -> bool:
        """Insert unless an artifact with the same identity exists; ``True`` if inserted."""
        ...

    def set_status(self, artifact_id: UUID, status: ArtifactStatus) -> None: ...

    def primary_location(self, artifact_id: UUID) -> StorageLocation | None: ...

    def locations_for_key(
        self, provider: StorageProvider, bucket: str, object_key: str
    ) -> list[StorageLocation]: ...

    def insert_location(self, location: StorageLocation) -> bool: ...

    def mark_location_verified(self, location_id: UUID, at: datetime) -> None: ...

    def set_location_status(self, location_id: UUID, status: StorageLocationStatus) -> None: ...

    def for_filing(
        self, filing_id: UUID, artifact_type: ArtifactType | None
    ) -> list[SourceArtifact]: ...

    def derived_row_counts(self, artifact_ids: Sequence[UUID]) -> dict[UUID, tuple[int, int]]:
        """Active ``(section_count, chunk_count)`` per normalized artifact (lineage view)."""
        ...


@runtime_checkable
class ArtifactStore(Protocol):
    def unit(self) -> AbstractContextManager[ArtifactUnit]: ...


def artifact_sort_key(artifact: SourceArtifact) -> tuple[str, str, int, str]:
    """Deterministic order of ``find`` / ``lineage``: type, document name, revision, id."""
    return (
        artifact.artifact_type.value,
        artifact.document_name or "",
        artifact.revision,
        str(artifact.artifact_id),
    )


@dataclass
class _ArtifactState:
    artifacts: dict[UUID, SourceArtifact] = field(default_factory=dict)
    locations: dict[UUID, StorageLocation] = field(default_factory=dict)

    def copy(self) -> _ArtifactState:
        return _ArtifactState(dict(self.artifacts), dict(self.locations))


def _same_identity(a: SourceArtifact, b: SourceArtifact) -> bool:
    if a.artifact_id == b.artifact_id:
        return True
    if a.artifact_class is not b.artifact_class:
        return False
    if a.artifact_class is ArtifactClass.original:
        assert a.http is not None and b.http is not None
        return (a.http.sec_source_url, a.sha256) == (b.http.sec_source_url, b.sha256)
    if a.derived_from_artifact_id is None or a.producer is None or b.producer is None:
        return False
    return (
        a.derived_from_artifact_id,
        a.artifact_type,
        a.producer.producer_name,
        a.producer.producer_version,
        a.producer.producer_config_hash,
    ) == (
        b.derived_from_artifact_id,
        b.artifact_type,
        b.producer.producer_name,
        b.producer.producer_version,
        b.producer.producer_config_hash,
    )


class _InMemoryArtifactUnit:
    def __init__(self, state: _ArtifactState) -> None:
        self._s = state

    def get(self, artifact_id: UUID) -> SourceArtifact | None:
        return self._s.artifacts.get(artifact_id)

    def latest_original_for_url(self, sec_source_url: str) -> SourceArtifact | None:
        matches = [
            a
            for a in self._s.artifacts.values()
            if a.artifact_class is ArtifactClass.original
            and a.http is not None
            and a.http.sec_source_url == sec_source_url
        ]
        return max(matches, key=lambda a: a.revision, default=None)

    def insert(self, artifact: SourceArtifact) -> bool:
        if any(_same_identity(artifact, a) for a in self._s.artifacts.values()):
            return False
        self._s.artifacts[artifact.artifact_id] = artifact.model_copy(
            update={"primary_location": None}
        )
        return True

    def set_status(self, artifact_id: UUID, status: ArtifactStatus) -> None:
        artifact = self._s.artifacts[artifact_id]
        self._s.artifacts[artifact_id] = artifact.model_copy(update={"status": status})

    def primary_location(self, artifact_id: UUID) -> StorageLocation | None:
        return next(
            (
                loc
                for loc in self._s.locations.values()
                if loc.artifact_id == artifact_id and loc.is_primary and loc.status == "active"
            ),
            None,
        )

    def locations_for_key(
        self, provider: StorageProvider, bucket: str, object_key: str
    ) -> list[StorageLocation]:
        return [
            loc
            for loc in self._s.locations.values()
            if (loc.provider, loc.bucket, loc.object_key) == (provider, bucket, object_key)
        ]

    def insert_location(self, location: StorageLocation) -> bool:
        if location.is_primary and self.primary_location(location.artifact_id) is not None:
            return False
        self._s.locations[location.location_id] = location
        return True

    def mark_location_verified(self, location_id: UUID, at: datetime) -> None:
        location = self._s.locations[location_id]
        self._s.locations[location_id] = location.model_copy(update={"checksum_verified_at": at})

    def set_location_status(self, location_id: UUID, status: StorageLocationStatus) -> None:
        location = self._s.locations[location_id]
        self._s.locations[location_id] = location.model_copy(update={"status": status.value})

    def for_filing(
        self, filing_id: UUID, artifact_type: ArtifactType | None
    ) -> list[SourceArtifact]:
        rows = [
            a
            for a in self._s.artifacts.values()
            if a.filing_id == filing_id and (artifact_type is None or a.artifact_type is artifact_type)
        ]
        return sorted(rows, key=artifact_sort_key)

    def derived_row_counts(self, artifact_ids: Sequence[UUID]) -> dict[UUID, tuple[int, int]]:
        # Sections and chunks are written by cii.ingestion; nothing is held in memory here.
        return {artifact_id: (0, 0) for artifact_id in artifact_ids}


class InMemoryArtifactStore:
    def __init__(self) -> None:
        self._state = _ArtifactState()
        self._lock = threading.RLock()

    @contextmanager
    def _unit(self) -> Iterator[ArtifactUnit]:
        with self._lock:
            working = self._state.copy()
            yield _InMemoryArtifactUnit(working)
            self._state = working

    def unit(self) -> AbstractContextManager[ArtifactUnit]:
        return self._unit()


__all__ = [
    "ArtifactStore",
    "ArtifactUnit",
    "FilingStore",
    "FilingUnit",
    "InMemoryArtifactStore",
    "InMemoryFilingStore",
    "artifact_sort_key",
]
