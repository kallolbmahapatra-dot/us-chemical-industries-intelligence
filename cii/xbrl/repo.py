"""``financial_fact`` repository (E §3.7; H §10.3). ``cii.xbrl`` is the table's only writer.

Semantics, identical for both implementations and checked by one conformance suite
(``tests/unit/xbrl/fact_repo_conformance.py``, run in memory and against PostgreSQL):

* ``upsert_companyfacts`` is keyed by ``fact_id``, which is the natural key
  ``(issuer, taxonomy, tag, unit, period_start, period_end, accession, dims_hash)`` (conventions
  §2.2; ``ux_fact_natural``). A new key is inserted (``first_seen_at = last_seen_at = now``,
  ``first_source_artifact_id = source_artifact_id``). A known key with the same value is
  refreshed: ``last_seen_at``, ``source_artifact_id``, ``frame`` and a newly resolved
  ``filing_id`` are updated. A known key with a different value, or one key delivered twice with
  different values in one load, is marked ``conflicted``; the stored value stays the first one
  delivered, so the row never silently changes value (H §10.3: conflicted facts are excluded from
  selection and surfaced to an administrator).
* ``query`` filters on the columns of ``ix_fact_lookup`` / ``ix_fact_accn`` and returns facts in a
  deterministic order (taxonomy, tag, unit, period end, period start, accession, fact_id).

The PostgreSQL implementation uses bound parameters only inside ``TransactionalDatabase``
transactions; one load is one transaction.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterable, Sequence
from dataclasses import replace
from datetime import date, datetime
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from cii.contracts.enums import FactSourceKind, FactStatus, PeriodType
from cii.contracts.facts import FactQuery, FinancialFact
from cii.platform.db import TransactionalDatabase
from cii.platform.request_cache import memo
from cii.xbrl.models import StoredFact, UpsertCounts


@runtime_checkable
class FactRepository(Protocol):
    def upsert_companyfacts(
        self, facts: Sequence[FinancialFact], *, now: datetime
    ) -> UpsertCounts: ...

    def query(self, q: FactQuery) -> list[FinancialFact]: ...

    def get_stored(self, fact_id: UUID) -> StoredFact | None: ...

    def count_active(self, issuer_id: UUID) -> int: ...

    def snapshot_delivered(self, issuer_id: UUID, source_artifact_id: UUID) -> bool:
        """Whether a stored fact of the issuer was last delivered by this snapshot: true once the
        snapshot has been projected (a load sets ``source_artifact_id`` on every fact it inserts
        or refreshes, conflicted ones included), false for a snapshot never loaded."""
        ...


def _sort_key(f: FinancialFact) -> tuple[str, str, str, date, date, str, str]:
    return (
        f.taxonomy,
        f.tag,
        f.unit,
        f.period_end,
        f.period_start or date.min,
        f.accession_number,
        str(f.fact_id),
    )


def _matches(f: FinancialFact, q: FactQuery) -> bool:
    return (
        f.issuer_id == q.issuer_id
        and (q.taxonomy is None or f.taxonomy == q.taxonomy)
        and (not q.tags or f.tag in q.tags)
        and (q.unit is None or f.unit == q.unit)
        and (q.period_type is None or f.period_type is q.period_type)
        and (q.period_end_from is None or f.period_end >= q.period_end_from)
        and (q.period_end_to is None or f.period_end <= q.period_end_to)
        and (q.accession_number is None or f.accession_number == q.accession_number)
        and (q.status is None or f.status is q.status)
    )


def _batch_conflicts(facts: Iterable[FinancialFact]) -> tuple[dict[UUID, FinancialFact], set[UUID]]:
    """First fact per key and the keys delivered twice with different values in one load."""
    first: dict[UUID, FinancialFact] = {}
    conflicts: set[UUID] = set()
    for fact in facts:
        seen = first.get(fact.fact_id)
        if seen is None:
            first[fact.fact_id] = fact
        elif seen.value_numeric != fact.value_numeric:
            conflicts.add(fact.fact_id)
    return first, conflicts


class InMemoryFactRepository:
    def __init__(self) -> None:
        self._rows: dict[UUID, StoredFact] = {}
        self._lock = threading.Lock()

    def upsert_companyfacts(self, facts: Sequence[FinancialFact], *, now: datetime) -> UpsertCounts:
        first, batch_conflicts = _batch_conflicts(facts)
        inserted = refreshed = conflicted = 0
        with self._lock:
            for fact_id, fact in first.items():
                existing = self._rows.get(fact_id)
                if existing is None:
                    status = (
                        FactStatus.conflicted if fact_id in batch_conflicts else FactStatus.active
                    )
                    self._rows[fact_id] = StoredFact(
                        fact=fact.model_copy(update={"status": status}),
                        first_source_artifact_id=fact.source_artifact_id,
                        first_seen_at=now,
                        last_seen_at=now,
                    )
                    if status is FactStatus.conflicted:
                        conflicted += 1
                    else:
                        inserted += 1
                    continue
                old = existing.fact
                conflict = fact_id in batch_conflicts or old.value_numeric != fact.value_numeric
                status = FactStatus.conflicted if conflict else old.status
                updated = old.model_copy(
                    update={
                        "status": status,
                        "source_artifact_id": fact.source_artifact_id,
                        "frame": fact.frame,
                        "filing_id": fact.filing_id or old.filing_id,
                    }
                )
                self._rows[fact_id] = replace(existing, fact=updated, last_seen_at=now)
                if conflict:
                    conflicted += 1
                else:
                    refreshed += 1
        return UpsertCounts(inserted=inserted, refreshed=refreshed, conflicted=conflicted)

    def query(self, q: FactQuery) -> list[FinancialFact]:
        with self._lock:
            rows = [stored.fact for stored in self._rows.values() if _matches(stored.fact, q)]
        return sorted(rows, key=_sort_key)

    def get_stored(self, fact_id: UUID) -> StoredFact | None:
        with self._lock:
            return self._rows.get(fact_id)

    def count_active(self, issuer_id: UUID) -> int:
        with self._lock:
            return sum(
                1
                for stored in self._rows.values()
                if stored.fact.issuer_id == issuer_id and stored.fact.status is FactStatus.active
            )

    def snapshot_delivered(self, issuer_id: UUID, source_artifact_id: UUID) -> bool:
        with self._lock:
            return any(
                stored.fact.issuer_id == issuer_id
                and stored.fact.source_artifact_id == source_artifact_id
                for stored in self._rows.values()
            )


_COLUMNS = (
    "fact_id, issuer_id, cik, taxonomy, tag, is_custom_taxonomy, unit, value_numeric, decimals, "
    "period_type, period_start, period_end, duration_days, reported_fiscal_year, "
    "reported_fiscal_period, form, filed_date, accession_number, filing_id, frame, dimensions, "
    "dims_hash, source_kind, source_artifact_id, extraction_version, status, "
    "first_source_artifact_id, first_seen_at, last_seen_at"
)

_INSERT = text(
    "INSERT INTO cii.financial_fact (fact_id, issuer_id, cik, taxonomy, tag, is_custom_taxonomy, "
    "unit, value_numeric, decimals, period_type, period_start, period_end, reported_fiscal_year, "
    "reported_fiscal_period, form, filed_date, accession_number, filing_id, frame, dimensions, "
    "dims_hash, source_kind, source_artifact_id, first_source_artifact_id, extraction_version, "
    "status, first_seen_at, last_seen_at) VALUES (:fact_id, :issuer_id, :cik, :taxonomy, :tag, "
    ":is_custom_taxonomy, :unit, :value_numeric, :decimals, :period_type, :period_start, "
    ":period_end, :reported_fiscal_year, :reported_fiscal_period, :form, :filed_date, "
    ":accession_number, :filing_id, :frame, CAST(:dimensions AS jsonb), :dims_hash, :source_kind, "
    ":source_artifact_id, :source_artifact_id, :extraction_version, :status, :now, :now)"
)

_REFRESH = text(
    "UPDATE cii.financial_fact SET last_seen_at = :now, source_artifact_id = :source_artifact_id, "
    "frame = :frame, filing_id = COALESCE(:filing_id, filing_id), status = :status "
    "WHERE fact_id = :fact_id"
)


def _fact_from_row(row: Any) -> FinancialFact:
    m = row._mapping
    return FinancialFact(
        fact_id=m["fact_id"],
        issuer_id=m["issuer_id"],
        cik=m["cik"],
        taxonomy=m["taxonomy"],
        tag=m["tag"],
        is_custom_taxonomy=m["is_custom_taxonomy"],
        unit=m["unit"],
        value_numeric=m["value_numeric"],
        decimals=m["decimals"],
        period_type=PeriodType(m["period_type"]),
        period_start=m["period_start"],
        period_end=m["period_end"],
        duration_days=m["duration_days"],
        reported_fiscal_year=m["reported_fiscal_year"],
        reported_fiscal_period=m["reported_fiscal_period"],
        form=m["form"],
        filed_date=m["filed_date"],
        accession_number=m["accession_number"],
        filing_id=m["filing_id"],
        frame=m["frame"],
        dimensions=dict(m["dimensions"] or {}),
        dims_hash=m["dims_hash"],
        source_kind=FactSourceKind(m["source_kind"]),
        source_artifact_id=m["source_artifact_id"],
        extraction_version=m["extraction_version"],
        status=FactStatus(m["status"]),
    )


def _insert_params(fact: FinancialFact, status: FactStatus, now: datetime) -> dict[str, Any]:
    return {
        "fact_id": fact.fact_id,
        "issuer_id": fact.issuer_id,
        "cik": fact.cik,
        "taxonomy": fact.taxonomy,
        "tag": fact.tag,
        "is_custom_taxonomy": fact.is_custom_taxonomy,
        "unit": fact.unit,
        "value_numeric": fact.value_numeric,
        "decimals": fact.decimals,
        "period_type": fact.period_type.value,
        "period_start": fact.period_start,
        "period_end": fact.period_end,
        "reported_fiscal_year": fact.reported_fiscal_year,
        "reported_fiscal_period": fact.reported_fiscal_period,
        "form": fact.form,
        "filed_date": fact.filed_date,
        "accession_number": fact.accession_number,
        "filing_id": fact.filing_id,
        "frame": fact.frame,
        "dimensions": json.dumps(fact.dimensions, sort_keys=True),
        "dims_hash": fact.dims_hash,
        "source_kind": fact.source_kind.value,
        "source_artifact_id": fact.source_artifact_id,
        "extraction_version": fact.extraction_version,
        "status": status.value,
        "now": now,
    }


class PostgresFactRepository:
    """``financial_fact`` in PostgreSQL (role ``cii_worker`` writes, ``cii_app`` reads)."""

    def __init__(self, db: TransactionalDatabase) -> None:
        self._db = db

    def upsert_companyfacts(self, facts: Sequence[FinancialFact], *, now: datetime) -> UpsertCounts:
        first, batch_conflicts = _batch_conflicts(facts)
        if not first:
            return UpsertCounts(inserted=0, refreshed=0, conflicted=0)
        inserted = refreshed = conflicted = 0
        with self._db.transaction() as conn:
            existing = self._existing(conn, list(first))
            inserts: list[dict[str, Any]] = []
            refreshes: list[dict[str, Any]] = []
            for fact_id, fact in first.items():
                old = existing.get(fact_id)
                if old is None:
                    status = (
                        FactStatus.conflicted if fact_id in batch_conflicts else FactStatus.active
                    )
                    inserts.append(_insert_params(fact, status, now))
                    if status is FactStatus.conflicted:
                        conflicted += 1
                    else:
                        inserted += 1
                    continue
                old_value, old_status = old
                conflict = fact_id in batch_conflicts or old_value != fact.value_numeric
                status = FactStatus.conflicted if conflict else old_status
                refreshes.append(
                    {
                        "fact_id": fact_id,
                        "now": now,
                        "source_artifact_id": fact.source_artifact_id,
                        "frame": fact.frame,
                        "filing_id": fact.filing_id,
                        "status": status.value,
                    }
                )
                if conflict:
                    conflicted += 1
                else:
                    refreshed += 1
            if inserts:
                conn.execute(_INSERT, inserts)
            if refreshes:
                conn.execute(_REFRESH, refreshes)
        return UpsertCounts(inserted=inserted, refreshed=refreshed, conflicted=conflicted)

    @staticmethod
    def _existing(conn: Connection, ids: list[UUID]) -> dict[UUID, tuple[Any, FactStatus]]:
        rows = conn.execute(
            text(
                "SELECT fact_id, value_numeric, status FROM cii.financial_fact "
                "WHERE fact_id = ANY (CAST(:ids AS uuid[]))"
            ),
            {"ids": ids},
        ).all()
        return {row[0]: (row[1], FactStatus(row[2])) for row in rows}

    def query(self, q: FactQuery) -> list[FinancialFact]:
        return memo(("facts", q.model_dump_json()), lambda: self._query(q))

    def _query(self, q: FactQuery) -> list[FinancialFact]:
        with self._db.transaction() as conn:
            rows = conn.execute(
                text(
                    f"SELECT {_COLUMNS} FROM cii.financial_fact WHERE issuer_id = :issuer_id "
                    "AND (CAST(:taxonomy AS text) IS NULL OR taxonomy = :taxonomy) "
                    "AND (cardinality(CAST(:tags AS text[])) = 0 "
                    "     OR tag = ANY (CAST(:tags AS text[]))) "
                    "AND (CAST(:unit AS text) IS NULL OR unit = :unit) "
                    "AND (CAST(:period_type AS text) IS NULL OR period_type = :period_type) "
                    "AND (CAST(:end_from AS date) IS NULL OR period_end >= :end_from) "
                    "AND (CAST(:end_to AS date) IS NULL OR period_end <= :end_to) "
                    "AND (CAST(:accession AS text) IS NULL OR accession_number = :accession) "
                    "AND (CAST(:status AS text) IS NULL OR status = :status) "
                    "ORDER BY taxonomy, tag, unit, period_end, period_start NULLS FIRST, "
                    "accession_number, fact_id"
                ),
                {
                    "issuer_id": q.issuer_id,
                    "taxonomy": q.taxonomy,
                    "tags": list(q.tags),
                    "unit": q.unit,
                    "period_type": q.period_type.value if q.period_type else None,
                    "end_from": q.period_end_from,
                    "end_to": q.period_end_to,
                    "accession": q.accession_number,
                    "status": q.status.value if q.status else None,
                },
            ).all()
        facts = [_fact_from_row(row) for row in rows]
        # Python and PostgreSQL collations may order text differently; keep one order everywhere.
        return sorted(facts, key=_sort_key)

    def get_stored(self, fact_id: UUID) -> StoredFact | None:
        with self._db.transaction() as conn:
            row = conn.execute(
                text(f"SELECT {_COLUMNS} FROM cii.financial_fact WHERE fact_id = :fact_id"),
                {"fact_id": fact_id},
            ).first()
        if row is None:
            return None
        m = row._mapping
        return StoredFact(
            fact=_fact_from_row(row),
            first_source_artifact_id=m["first_source_artifact_id"],
            first_seen_at=m["first_seen_at"],
            last_seen_at=m["last_seen_at"],
        )

    def count_active(self, issuer_id: UUID) -> int:
        with self._db.transaction() as conn:
            value = conn.execute(
                text(
                    "SELECT count(*) FROM cii.financial_fact "
                    "WHERE issuer_id = :issuer_id AND status = 'active'"
                ),
                {"issuer_id": issuer_id},
            ).scalar_one()
        return int(value)

    def snapshot_delivered(self, issuer_id: UUID, source_artifact_id: UUID) -> bool:
        with self._db.transaction() as conn:
            found = conn.execute(
                text(
                    "SELECT 1 FROM cii.financial_fact "
                    "WHERE issuer_id = :issuer_id AND source_artifact_id = :source_artifact_id LIMIT 1"
                ),
                {"issuer_id": issuer_id, "source_artifact_id": source_artifact_id},
            ).first()
        return found is not None


__all__ = ["FactRepository", "InMemoryFactRepository", "PostgresFactRepository"]
