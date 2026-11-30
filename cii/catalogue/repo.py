"""Catalogue repository (E §3.3, §3.5; F §1: ``cii.catalogue`` is the only writer of these tables).

Tables: ``issuer``, ``issuer_alias``, ``issuer_ticker_observation``, ``issuer_sic_observation``,
``issuer_eligibility_decision`` (append-only), ``issuer_relationship``, ``discovery_run``,
``availability_run``; read only: ``ref_edgar_location_code``.

Semantics shared by ``InMemoryCatalogueRepository`` and ``PostgresCatalogueRepository``
(``cii/catalogue/pg_repo.py``), checked by one conformance suite
(``tests/unit/catalogue/repo_conformance.py``):

* ``save_issuer`` upserts by ``issuer_id`` but never changes ``classification``,
  ``business_category`` or ``current_decision_id`` of an existing row: those change only through
  ``append_decisions``, which inserts decisions and updates the denormalized columns atomically
  (all writes of one call or none).
* Decisions are never updated or deleted.
* ``save_aliases`` is idempotent on ``(issuer, alias_type, normalized_name, sec_valid_from)`` and
  refreshes ``last_observed_at``; observation plans (G §4.3) touch, close and insert observations
  of one issuer in one transaction.
* ``latest_availability`` is the newest run by ``check_time`` (any status);
  ``latest_successful_availability`` the newest succeeded run.
"""

from __future__ import annotations

import threading
from collections.abc import Sequence
from dataclasses import replace
from typing import Protocol, runtime_checkable
from uuid import UUID

from cii.catalogue.models import (
    AliasRecord,
    DecisionWrite,
    DiscoveryRunRecord,
    IssuerRecord,
    LocationCode,
    RelationshipRecord,
    SicObservationRecord,
    SicPlan,
    StoredAvailabilityRun,
    TickerObservationRecord,
    TickerPlan,
)
from cii.contracts.enums import ErrorCode, IndustryClassification, RelationshipStatus
from cii.contracts.errors import StorageError
from cii.contracts.issuer import EligibilityDecision


def _write_failed(reason: str) -> StorageError:
    return StorageError(
        ErrorCode.STORE_WRITE_FAILED,
        retryable=False,
        user_message="The catalogue could not be updated.",
        details={"reason": reason},
    )


@runtime_checkable
class CatalogueRepository(Protocol):
    # issuers
    def get_issuer(self, issuer_id: UUID) -> IssuerRecord | None: ...

    def find_issuer_by_cik(self, cik: str) -> IssuerRecord | None: ...

    def list_issuers(self) -> list[IssuerRecord]: ...

    def save_issuer(self, rec: IssuerRecord) -> None: ...

    def location_code(self, code: str) -> LocationCode | None: ...

    # aliases and observations
    def list_aliases(self, issuer_id: UUID) -> list[AliasRecord]: ...

    def save_aliases(self, aliases: Sequence[AliasRecord]) -> None: ...

    def list_ticker_observations(self, issuer_id: UUID) -> list[TickerObservationRecord]: ...

    def apply_ticker_plan(self, issuer_id: UUID, plan: TickerPlan) -> None: ...

    def list_sic_observations(self, issuer_id: UUID) -> list[SicObservationRecord]: ...

    def apply_sic_plan(self, issuer_id: UUID, plan: SicPlan) -> None: ...

    # eligibility decisions (append-only)
    def list_decisions(self, issuer_id: UUID) -> list[EligibilityDecision]: ...

    def get_decision(self, decision_id: UUID) -> EligibilityDecision | None: ...

    def append_decisions(self, writes: Sequence[DecisionWrite]) -> None: ...

    # relationships
    def list_relationships(self, issuer_id: UUID) -> list[RelationshipRecord]: ...

    def list_confirmed_relationships(self) -> list[RelationshipRecord]:
        """Every ``confirmed`` relationship, oldest first (one read for the whole catalogue)."""
        ...

    def save_relationship(self, rec: RelationshipRecord) -> None: ...

    # discovery runs
    def save_discovery_run(self, rec: DiscoveryRunRecord) -> None: ...

    def get_discovery_run(self, run_id: UUID) -> DiscoveryRunRecord | None: ...

    # availability runs
    def save_availability(self, run: StoredAvailabilityRun) -> None: ...

    def latest_availability(self, issuer_id: UUID) -> StoredAvailabilityRun | None: ...

    def latest_successful_availability(self, issuer_id: UUID) -> StoredAvailabilityRun | None: ...


class InMemoryCatalogueRepository:
    """Plain-Python catalogue tables for unit tests and the offline composition."""

    def __init__(self, location_codes: Sequence[LocationCode] = ()) -> None:
        self._lock = threading.RLock()
        self._issuers: dict[UUID, IssuerRecord] = {}
        self._codes = {c.code: c for c in location_codes}
        self._aliases: dict[tuple[UUID, str, str, object], AliasRecord] = {}
        self._tickers: dict[UUID, TickerObservationRecord] = {}
        self._sics: dict[UUID, SicObservationRecord] = {}
        self._decisions: dict[UUID, EligibilityDecision] = {}
        self._decision_order: list[UUID] = []
        self._relationships: dict[tuple[UUID, UUID, str], RelationshipRecord] = {}
        self._runs: dict[UUID, DiscoveryRunRecord] = {}
        self._availability: list[StoredAvailabilityRun] = []

    # --- issuers --------------------------------------------------------------------------

    def get_issuer(self, issuer_id: UUID) -> IssuerRecord | None:
        with self._lock:
            return self._issuers.get(issuer_id)

    def find_issuer_by_cik(self, cik: str) -> IssuerRecord | None:
        with self._lock:
            return next((i for i in self._issuers.values() if i.cik == cik), None)

    def list_issuers(self) -> list[IssuerRecord]:
        with self._lock:
            return sorted(self._issuers.values(), key=lambda i: i.cik)

    def save_issuer(self, rec: IssuerRecord) -> None:
        with self._lock:
            existing = self._issuers.get(rec.issuer_id)
            if existing is not None:
                rec = replace(
                    rec,
                    classification=existing.classification,
                    business_category=existing.business_category,
                    current_decision_id=existing.current_decision_id,
                    first_seen_at=existing.first_seen_at,
                    first_discovery_run_id=existing.first_discovery_run_id
                    or rec.first_discovery_run_id,
                )
            self._issuers[rec.issuer_id] = rec

    def location_code(self, code: str) -> LocationCode | None:
        return self._codes.get(code)

    # --- aliases and observations ---------------------------------------------------------

    def list_aliases(self, issuer_id: UUID) -> list[AliasRecord]:
        with self._lock:
            rows = [a for a in self._aliases.values() if a.issuer_id == issuer_id]
        return sorted(rows, key=_alias_key)

    def save_aliases(self, aliases: Sequence[AliasRecord]) -> None:
        with self._lock:
            for alias in aliases:
                key = (
                    alias.issuer_id,
                    alias.alias_type,
                    alias.normalized_name,
                    alias.sec_valid_from,
                )
                existing = self._aliases.get(key)
                if existing is None:
                    self._aliases[key] = alias
                else:
                    self._aliases[key] = replace(
                        existing,
                        name=alias.name,
                        sec_valid_to=alias.sec_valid_to,
                        last_observed_at=alias.last_observed_at,
                    )

    def list_ticker_observations(self, issuer_id: UUID) -> list[TickerObservationRecord]:
        with self._lock:
            rows = [t for t in self._tickers.values() if t.issuer_id == issuer_id]
        return sorted(rows, key=lambda t: (t.first_observed_at, t.ticker, t.exchange or ""))

    def apply_ticker_plan(self, issuer_id: UUID, plan: TickerPlan) -> None:
        with self._lock:
            for obs_id in plan.touch:
                row = self._tickers[obs_id]
                self._tickers[obs_id] = replace(row, last_observed_at=plan.observed_at)
            for obs_id in plan.close:
                self._tickers[obs_id] = replace(self._tickers[obs_id], is_current=False)
            for new in plan.insert:
                self._tickers[new.observation_id] = new

    def list_sic_observations(self, issuer_id: UUID) -> list[SicObservationRecord]:
        with self._lock:
            rows = [s for s in self._sics.values() if s.issuer_id == issuer_id]
        return sorted(rows, key=lambda s: (s.first_observed_at, s.sic))

    def apply_sic_plan(self, issuer_id: UUID, plan: SicPlan) -> None:
        with self._lock:
            for obs_id in plan.touch:
                row = self._sics[obs_id]
                self._sics[obs_id] = replace(
                    row, last_observed_at=plan.observed_at, last_run_id=plan.run_id
                )
            for obs_id in plan.close:
                self._sics[obs_id] = replace(self._sics[obs_id], is_current=False)
            for new in plan.insert:
                self._sics[new.observation_id] = new

    # --- decisions ------------------------------------------------------------------------

    def list_decisions(self, issuer_id: UUID) -> list[EligibilityDecision]:
        with self._lock:
            return [
                self._decisions[d]
                for d in self._decision_order
                if self._decisions[d].issuer_id == issuer_id
            ]

    def get_decision(self, decision_id: UUID) -> EligibilityDecision | None:
        with self._lock:
            return self._decisions.get(decision_id)

    def append_decisions(self, writes: Sequence[DecisionWrite]) -> None:
        with self._lock:
            # Validate everything first so that a failing write leaves nothing behind.
            for write in writes:
                d = write.decision
                if d.issuer_id not in self._issuers:
                    raise _write_failed("unknown_issuer")
                if d.decision_id in self._decisions:
                    raise _write_failed("duplicate_decision_id")
            for write in writes:
                d = write.decision
                self._decisions[d.decision_id] = d
                self._decision_order.append(d.decision_id)
                issuer = self._issuers[d.issuer_id]
                self._issuers[d.issuer_id] = replace(
                    issuer,
                    classification=d.classification,
                    business_category=d.business_category,
                    current_decision_id=d.decision_id,
                )

    # --- relationships --------------------------------------------------------------------

    def list_relationships(self, issuer_id: UUID) -> list[RelationshipRecord]:
        with self._lock:
            rows = [
                r
                for r in self._relationships.values()
                if issuer_id in (r.subject_issuer_id, r.object_issuer_id)
            ]
        return sorted(rows, key=lambda r: (r.recorded_at, str(r.relationship_id)))

    def list_confirmed_relationships(self) -> list[RelationshipRecord]:
        with self._lock:
            rows = [
                r for r in self._relationships.values() if r.status is RelationshipStatus.confirmed
            ]
        return sorted(rows, key=lambda r: (r.recorded_at, str(r.relationship_id)))

    def save_relationship(self, rec: RelationshipRecord) -> None:
        with self._lock:
            key = (rec.subject_issuer_id, rec.object_issuer_id, rec.relationship_type.value)
            existing = self._relationships.get(key)
            if existing is not None:
                rec = replace(rec, relationship_id=existing.relationship_id)
            self._relationships[key] = rec

    # --- discovery runs -------------------------------------------------------------------

    def save_discovery_run(self, rec: DiscoveryRunRecord) -> None:
        with self._lock:
            self._runs[rec.run_id] = rec

    def get_discovery_run(self, run_id: UUID) -> DiscoveryRunRecord | None:
        with self._lock:
            return self._runs.get(run_id)

    # --- availability ---------------------------------------------------------------------

    def save_availability(self, run: StoredAvailabilityRun) -> None:
        with self._lock:
            if run.result.issuer_id not in self._issuers:
                raise _write_failed("unknown_issuer")
            self._availability.append(run)

    def latest_availability(self, issuer_id: UUID) -> StoredAvailabilityRun | None:
        return self._latest(issuer_id, succeeded_only=False)

    def latest_successful_availability(self, issuer_id: UUID) -> StoredAvailabilityRun | None:
        return self._latest(issuer_id, succeeded_only=True)

    def _latest(self, issuer_id: UUID, *, succeeded_only: bool) -> StoredAvailabilityRun | None:
        with self._lock:
            runs = [
                (index, run)
                for index, run in enumerate(self._availability)
                if run.result.issuer_id == issuer_id
                and (not succeeded_only or run.result.run_status == "succeeded")
            ]
        if not runs:
            return None
        return max(runs, key=lambda item: (item[1].result.check_time, item[0]))[1]


def _alias_key(a: AliasRecord) -> tuple[str, str, str]:
    valid_from = a.sec_valid_from.isoformat() if a.sec_valid_from else ""
    return (a.alias_type, valid_from, a.normalized_name)


def is_research_eligible_classification(classification: IndustryClassification) -> bool:
    return classification in (IndustryClassification.core, IndustryClassification.adjacent)


__all__ = [
    "CatalogueRepository",
    "InMemoryCatalogueRepository",
    "is_research_eligible_classification",
]
