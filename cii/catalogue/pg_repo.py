"""PostgreSQL implementation of ``CatalogueRepository`` and of the catalogue read model.

Same semantics as ``InMemoryCatalogueRepository`` (``cii/catalogue/repo.py``), proven by the
shared conformance suite. SQLAlchemy Core ``text()`` with bound parameters only, inside
``TransactionalDatabase.transaction()``; table and column names are constants of this file.
Writes run as ``cii_worker`` (pipeline tables, E §3.13); ``PostgresCatalogueReadModel`` reads the
views ``v_catalogue`` / ``v_issuer_availability_current`` and works as ``cii_app``.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from cii.catalogue.models import (
    AliasRecord,
    CatalogueRow,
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
from cii.contracts.availability import AvailabilityResult, DownloadTest, ExpectedCoverage
from cii.contracts.enums import (
    AvailabilityReason,
    BusinessCategory,
    CompanyFactsStatus,
    ConsistencyStatus,
    DataTier,
    DecisionBasis,
    DiscoveryPresence,
    DiscoverySourceKind,
    DownloadTestStatus,
    ExchangeListingStatus,
    IndustryClassification,
    PublishedTier,
    RelationshipStatus,
    RelationshipType,
    RunLifecycleStatus,
    SecReportingStatus,
)
from cii.contracts.facts import ConceptCoverage
from cii.contracts.filing import FilingRef
from cii.contracts.issuer import EligibilityDecision, EvidenceRef, RuleTraceEntry
from cii.platform.db import TransactionalDatabase

_ISSUER_COLUMNS = (
    "issuer_id, cik, current_name, entity_type, current_sic, current_sic_description, "
    "filer_category, fiscal_year_end_mmdd, incorporation_code, incorporation_jurisdiction, "
    "incorporation_country, business_address_country, us_domiciled, domicile_rule_version, "
    "sec_reporting_status, last_periodic_filing_date, exchange_listing_status, classification, "
    "business_category, current_decision_id, discovery_presence, first_discovery_run_id, "
    "last_seen_run_id, first_seen_at, last_seen_at, latest_submissions_artifact_id"
)

_UPSERT_ISSUER = text(
    "INSERT INTO cii.issuer (issuer_id, cik, current_name, entity_type, current_sic, "
    "current_sic_description, filer_category, fiscal_year_end_mmdd, incorporation_code, "
    "incorporation_jurisdiction, incorporation_country, business_address_country, us_domiciled, "
    "domicile_rule_version, sec_reporting_status, last_periodic_filing_date, "
    "exchange_listing_status, classification, business_category, discovery_presence, "
    "first_discovery_run_id, last_seen_run_id, first_seen_at, last_seen_at, "
    "latest_submissions_artifact_id, updated_at) VALUES (:issuer_id, :cik, :current_name, "
    ":entity_type, :current_sic, :current_sic_description, :filer_category, "
    ":fiscal_year_end_mmdd, :incorporation_code, :incorporation_jurisdiction, "
    ":incorporation_country, :business_address_country, :us_domiciled, :domicile_rule_version, "
    ":sec_reporting_status, :last_periodic_filing_date, :exchange_listing_status, "
    ":classification, :business_category, :discovery_presence, :first_discovery_run_id, "
    ":last_seen_run_id, :first_seen_at, :last_seen_at, :latest_submissions_artifact_id, "
    ":last_seen_at) "
    "ON CONFLICT (issuer_id) DO UPDATE SET current_name = EXCLUDED.current_name, "
    "entity_type = EXCLUDED.entity_type, current_sic = EXCLUDED.current_sic, "
    "current_sic_description = EXCLUDED.current_sic_description, "
    "filer_category = EXCLUDED.filer_category, "
    "fiscal_year_end_mmdd = EXCLUDED.fiscal_year_end_mmdd, "
    "incorporation_code = EXCLUDED.incorporation_code, "
    "incorporation_jurisdiction = EXCLUDED.incorporation_jurisdiction, "
    "incorporation_country = EXCLUDED.incorporation_country, "
    "business_address_country = EXCLUDED.business_address_country, "
    "us_domiciled = EXCLUDED.us_domiciled, domicile_rule_version = EXCLUDED.domicile_rule_version, "
    "sec_reporting_status = EXCLUDED.sec_reporting_status, "
    "last_periodic_filing_date = EXCLUDED.last_periodic_filing_date, "
    "exchange_listing_status = EXCLUDED.exchange_listing_status, "
    "discovery_presence = EXCLUDED.discovery_presence, "
    "first_discovery_run_id = COALESCE(cii.issuer.first_discovery_run_id, "
    "EXCLUDED.first_discovery_run_id), "
    "last_seen_run_id = EXCLUDED.last_seen_run_id, last_seen_at = EXCLUDED.last_seen_at, "
    "latest_submissions_artifact_id = EXCLUDED.latest_submissions_artifact_id, "
    "updated_at = EXCLUDED.updated_at, row_version = cii.issuer.row_version + 1"
)

_ALIAS_COLUMNS = (
    "issuer_id, alias_type, name, normalized_name, sec_valid_from, sec_valid_to, source, "
    "first_observed_at, last_observed_at"
)
_TICKER_COLUMNS = (
    "observation_id, issuer_id, ticker, exchange, source, first_observed_at, last_observed_at, "
    "is_current"
)
_SIC_COLUMNS = (
    "observation_id, issuer_id, sic, sic_description, source, first_observed_at, "
    "last_observed_at, first_run_id, last_run_id, is_current"
)
_DECISION_COLUMNS = (
    "decision_id, issuer_id, classification, business_category, decision_basis, rules_version, "
    "rule_trace, reason_codes, evidence, rationale, decided_by, decided_at, supersedes_decision_id"
)
_RELATIONSHIP_COLUMNS = (
    "relationship_id, subject_issuer_id, object_issuer_id, relationship_type, effective_date, "
    "basis, evidence, status, recorded_by, recorded_at"
)
_RUN_COLUMNS = (
    "run_id, source_kind, started_at, finished_at, status, rules_version, discovery_config, "
    "source_metadata, counts, candidate_manifest_artifact_id, error"
)
_AVAILABILITY_COLUMNS = (
    "a.run_id, a.batch_id, a.issuer_id, i.cik, a.rules_version, a.check_time, "
    "a.window_start_date, a.window_end_date, a.submissions_artifact_id, "
    "a.companyfacts_artifact_id, a.tenk_count, a.tenk_amendment_count, a.tenq_count, "
    "a.tenq_amendment_count, a.eightk_selected_count, a.tenk_filing_dates, a.tenq_filing_dates, "
    "a.eightk_filing_dates, a.expected_coverage_detail, a.primary_download_status, "
    "a.download_tests, a.companyfacts_status, a.core_concept_coverage, a.xbrl_coverage_ratio, "
    "a.period_consistency_status, a.unit_consistency_status, a.data_tier, a.published_tier, "
    "a.failure_reasons, a.run_status"
)


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, default=str)


def _issuer_params(rec: IssuerRecord) -> dict[str, Any]:
    return {
        "issuer_id": rec.issuer_id,
        "cik": rec.cik,
        "current_name": rec.current_name,
        "entity_type": rec.entity_type,
        "current_sic": rec.current_sic,
        "current_sic_description": rec.current_sic_description,
        "filer_category": rec.filer_category,
        "fiscal_year_end_mmdd": rec.fiscal_year_end_mmdd,
        "incorporation_code": rec.incorporation_code,
        "incorporation_jurisdiction": rec.incorporation_jurisdiction,
        "incorporation_country": rec.incorporation_country,
        "business_address_country": rec.business_address_country,
        "us_domiciled": rec.us_domiciled,
        "domicile_rule_version": rec.domicile_rule_version,
        "sec_reporting_status": rec.sec_reporting_status.value,
        "last_periodic_filing_date": rec.last_periodic_filing_date,
        "exchange_listing_status": rec.exchange_listing_status.value,
        "classification": rec.classification.value,
        "business_category": rec.business_category.value,
        "discovery_presence": rec.discovery_presence.value,
        "first_discovery_run_id": rec.first_discovery_run_id,
        "last_seen_run_id": rec.last_seen_run_id,
        "first_seen_at": rec.first_seen_at,
        "last_seen_at": rec.last_seen_at,
        "latest_submissions_artifact_id": rec.latest_submissions_artifact_id,
    }


def _issuer_from_row(row: Any) -> IssuerRecord:
    m = row._mapping
    return IssuerRecord(
        issuer_id=m["issuer_id"],
        cik=m["cik"],
        current_name=m["current_name"],
        first_seen_at=m["first_seen_at"],
        last_seen_at=m["last_seen_at"],
        entity_type=m["entity_type"],
        current_sic=m["current_sic"],
        current_sic_description=m["current_sic_description"],
        filer_category=m["filer_category"],
        fiscal_year_end_mmdd=m["fiscal_year_end_mmdd"],
        incorporation_code=m["incorporation_code"],
        incorporation_jurisdiction=m["incorporation_jurisdiction"],
        incorporation_country=m["incorporation_country"],
        business_address_country=m["business_address_country"],
        us_domiciled=m["us_domiciled"],
        domicile_rule_version=m["domicile_rule_version"],
        sec_reporting_status=SecReportingStatus(m["sec_reporting_status"]),
        last_periodic_filing_date=m["last_periodic_filing_date"],
        exchange_listing_status=ExchangeListingStatus(m["exchange_listing_status"]),
        classification=IndustryClassification(m["classification"]),
        business_category=BusinessCategory(m["business_category"]),
        current_decision_id=m["current_decision_id"],
        discovery_presence=DiscoveryPresence(m["discovery_presence"]),
        first_discovery_run_id=m["first_discovery_run_id"],
        last_seen_run_id=m["last_seen_run_id"],
        latest_submissions_artifact_id=m["latest_submissions_artifact_id"],
    )


def _decision_from_row(row: Any) -> EligibilityDecision:
    m = row._mapping
    return EligibilityDecision(
        decision_id=m["decision_id"],
        issuer_id=m["issuer_id"],
        classification=IndustryClassification(m["classification"]),
        business_category=BusinessCategory(m["business_category"]),
        decision_basis=DecisionBasis(m["decision_basis"]),
        rules_version=m["rules_version"],
        rule_trace=[RuleTraceEntry.model_validate(e) for e in m["rule_trace"] or []],
        reason_codes=list(m["reason_codes"] or []),
        evidence=[EvidenceRef.model_validate(e) for e in m["evidence"] or []],
        rationale=m["rationale"],
        decided_by=m["decided_by"],
        decided_at=m["decided_at"],
        supersedes_decision_id=m["supersedes_decision_id"],
    )


def _relationship_from_row(row: Any) -> RelationshipRecord:
    m = row._mapping
    return RelationshipRecord(
        relationship_id=m["relationship_id"],
        subject_issuer_id=m["subject_issuer_id"],
        object_issuer_id=m["object_issuer_id"],
        relationship_type=RelationshipType(m["relationship_type"]),
        status=RelationshipStatus(m["status"]),
        basis=m["basis"],
        recorded_by=m["recorded_by"],
        recorded_at=m["recorded_at"],
        effective_date=m["effective_date"],
        evidence=tuple(m["evidence"] or ()),
    )


def _run_from_row(row: Any) -> DiscoveryRunRecord:
    m = row._mapping
    return DiscoveryRunRecord(
        run_id=m["run_id"],
        source_kind=DiscoverySourceKind(m["source_kind"]),
        status=RunLifecycleStatus(m["status"]),
        rules_version=m["rules_version"],
        started_at=m["started_at"],
        discovery_config=dict(m["discovery_config"] or {}),
        finished_at=m["finished_at"],
        source_metadata=dict(m["source_metadata"] or {}),
        counts=dict(m["counts"] or {}),
        candidate_manifest_artifact_id=m["candidate_manifest_artifact_id"],
        error=m["error"],
    )


def _availability_detail(run: StoredAvailabilityRun) -> dict[str, Any]:
    r = run.result
    return {
        "expected_coverage": r.expected_coverage.model_dump(mode="json"),
        "latest_tracked": r.latest_tracked.model_dump(mode="json") if r.latest_tracked else None,
        "latest_periodic": r.latest_periodic.model_dump(mode="json") if r.latest_periodic else None,
        "last_success_at": r.last_success_at.isoformat() if r.last_success_at else None,
        "is_stale": r.is_stale,
    }


def _availability_from_row(row: Any) -> StoredAvailabilityRun:
    m = row._mapping
    detail = m["expected_coverage_detail"] or {}
    ratio = m["xbrl_coverage_ratio"]
    result = AvailabilityResult(
        run_id=m["run_id"],
        issuer_id=m["issuer_id"],
        cik=m["cik"],
        rules_version=m["rules_version"],
        check_time=m["check_time"],
        window_start_date=m["window_start_date"],
        window_end_date=m["window_end_date"],
        tenk_count=m["tenk_count"],
        tenk_amendment_count=m["tenk_amendment_count"],
        tenq_count=m["tenq_count"],
        tenq_amendment_count=m["tenq_amendment_count"],
        eightk_selected_count=m["eightk_selected_count"],
        tenk_filing_dates=list(m["tenk_filing_dates"] or []),
        tenq_filing_dates=list(m["tenq_filing_dates"] or []),
        eightk_filing_dates=list(m["eightk_filing_dates"] or []),
        latest_tracked=(
            FilingRef.model_validate(detail["latest_tracked"])
            if detail.get("latest_tracked")
            else None
        ),
        latest_periodic=(
            FilingRef.model_validate(detail["latest_periodic"])
            if detail.get("latest_periodic")
            else None
        ),
        expected_coverage=ExpectedCoverage.model_validate(detail["expected_coverage"]),
        primary_download_status=DownloadTestStatus(m["primary_download_status"]),
        download_tests=[DownloadTest.model_validate(t) for t in m["download_tests"] or []],
        companyfacts_status=CompanyFactsStatus(m["companyfacts_status"]),
        core_concept_coverage=[
            ConceptCoverage.model_validate(c) for c in m["core_concept_coverage"] or []
        ],
        xbrl_coverage_ratio=Decimal(ratio) if ratio is not None else None,
        period_consistency_status=ConsistencyStatus(m["period_consistency_status"]),
        unit_consistency_status=ConsistencyStatus(m["unit_consistency_status"]),
        data_tier=DataTier(m["data_tier"]) if m["data_tier"] else None,
        published_tier=PublishedTier(m["published_tier"]),
        failure_reasons=[AvailabilityReason(r) for r in m["failure_reasons"] or []],
        run_status=m["run_status"],
        last_success_at=detail.get("last_success_at"),
        is_stale=bool(detail.get("is_stale", False)),
    )
    return StoredAvailabilityRun(
        result=result,
        batch_id=m["batch_id"],
        submissions_artifact_id=m["submissions_artifact_id"],
        companyfacts_artifact_id=m["companyfacts_artifact_id"],
    )


class PostgresCatalogueRepository:
    """``CatalogueRepository`` on the catalogue tables of migrations 0003 and 0005."""

    def __init__(self, db: TransactionalDatabase) -> None:
        self._db = db

    # --- issuers --------------------------------------------------------------------------

    def get_issuer(self, issuer_id: UUID) -> IssuerRecord | None:
        with self._db.transaction() as conn:
            row = conn.execute(
                text(f"SELECT {_ISSUER_COLUMNS} FROM cii.issuer WHERE issuer_id = :id"),
                {"id": issuer_id},
            ).first()
        return _issuer_from_row(row) if row is not None else None

    def find_issuer_by_cik(self, cik: str) -> IssuerRecord | None:
        with self._db.transaction() as conn:
            row = conn.execute(
                text(f"SELECT {_ISSUER_COLUMNS} FROM cii.issuer WHERE cik = :cik"), {"cik": cik}
            ).first()
        return _issuer_from_row(row) if row is not None else None

    def list_issuers(self) -> list[IssuerRecord]:
        with self._db.transaction() as conn:
            rows = conn.execute(text(f"SELECT {_ISSUER_COLUMNS} FROM cii.issuer ORDER BY cik"))
            return [_issuer_from_row(row) for row in rows]

    def save_issuer(self, rec: IssuerRecord) -> None:
        with self._db.transaction() as conn:
            conn.execute(_UPSERT_ISSUER, _issuer_params(rec))

    def location_code(self, code: str) -> LocationCode | None:
        with self._db.transaction() as conn:
            row = conn.execute(
                text(
                    "SELECT code, name, iso_country, is_us_state_or_dc, is_us_territory "
                    "FROM cii.ref_edgar_location_code WHERE code = :code"
                ),
                {"code": code},
            ).first()
        if row is None:
            return None
        m = row._mapping
        return LocationCode(
            code=m["code"],
            name=m["name"],
            iso_country=m["iso_country"],
            is_us_state_or_dc=m["is_us_state_or_dc"],
            is_us_territory=m["is_us_territory"],
        )

    # --- aliases and observations ---------------------------------------------------------

    def list_aliases(self, issuer_id: UUID) -> list[AliasRecord]:
        with self._db.transaction() as conn:
            rows = conn.execute(
                text(
                    f"SELECT {_ALIAS_COLUMNS} FROM cii.issuer_alias WHERE issuer_id = :id "
                    "ORDER BY alias_type, sec_valid_from NULLS FIRST, normalized_name"
                ),
                {"id": issuer_id},
            ).all()
        out = [AliasRecord(**dict(row._mapping)) for row in rows]
        return sorted(out, key=_alias_sort)

    def save_aliases(self, aliases: Sequence[AliasRecord]) -> None:
        if not aliases:
            return
        with self._db.transaction() as conn:
            conn.execute(
                text(
                    f"INSERT INTO cii.issuer_alias ({_ALIAS_COLUMNS}) VALUES (:issuer_id, "
                    ":alias_type, :name, :normalized_name, :sec_valid_from, :sec_valid_to, "
                    ":source, :first_observed_at, :last_observed_at) "
                    "ON CONFLICT ON CONSTRAINT ux_alias DO UPDATE SET name = EXCLUDED.name, "
                    "sec_valid_to = EXCLUDED.sec_valid_to, "
                    "last_observed_at = EXCLUDED.last_observed_at"
                ),
                [vars(a) for a in aliases],
            )

    def list_ticker_observations(self, issuer_id: UUID) -> list[TickerObservationRecord]:
        with self._db.transaction() as conn:
            rows = conn.execute(
                text(
                    f"SELECT {_TICKER_COLUMNS} FROM cii.issuer_ticker_observation "
                    "WHERE issuer_id = :id"
                ),
                {"id": issuer_id},
            ).all()
        out = [TickerObservationRecord(**dict(row._mapping)) for row in rows]
        return sorted(out, key=lambda t: (t.first_observed_at, t.ticker, t.exchange or ""))

    def apply_ticker_plan(self, issuer_id: UUID, plan: TickerPlan) -> None:
        with self._db.transaction() as conn:
            if plan.touch:
                conn.execute(
                    text(
                        "UPDATE cii.issuer_ticker_observation SET last_observed_at = :at "
                        "WHERE issuer_id = :issuer_id AND observation_id = ANY (CAST(:ids AS uuid[]))"
                    ),
                    {"at": plan.observed_at, "issuer_id": issuer_id, "ids": list(plan.touch)},
                )
            if plan.close:
                conn.execute(
                    text(
                        "UPDATE cii.issuer_ticker_observation SET is_current = false "
                        "WHERE issuer_id = :issuer_id AND observation_id = ANY (CAST(:ids AS uuid[]))"
                    ),
                    {"issuer_id": issuer_id, "ids": list(plan.close)},
                )
            if plan.insert:
                conn.execute(
                    text(
                        f"INSERT INTO cii.issuer_ticker_observation ({_TICKER_COLUMNS}) VALUES "
                        "(:observation_id, :issuer_id, :ticker, :exchange, :source, "
                        ":first_observed_at, :last_observed_at, :is_current)"
                    ),
                    [vars(t) for t in plan.insert],
                )

    def list_sic_observations(self, issuer_id: UUID) -> list[SicObservationRecord]:
        with self._db.transaction() as conn:
            rows = conn.execute(
                text(
                    f"SELECT {_SIC_COLUMNS} FROM cii.issuer_sic_observation WHERE issuer_id = :id"
                ),
                {"id": issuer_id},
            ).all()
        out = [SicObservationRecord(**dict(row._mapping)) for row in rows]
        return sorted(out, key=lambda s: (s.first_observed_at, s.sic))

    def apply_sic_plan(self, issuer_id: UUID, plan: SicPlan) -> None:
        with self._db.transaction() as conn:
            if plan.touch:
                conn.execute(
                    text(
                        "UPDATE cii.issuer_sic_observation SET last_observed_at = :at, "
                        "last_run_id = :run_id WHERE issuer_id = :issuer_id "
                        "AND observation_id = ANY (CAST(:ids AS uuid[]))"
                    ),
                    {
                        "at": plan.observed_at,
                        "run_id": plan.run_id,
                        "issuer_id": issuer_id,
                        "ids": list(plan.touch),
                    },
                )
            if plan.close:
                conn.execute(
                    text(
                        "UPDATE cii.issuer_sic_observation SET is_current = false "
                        "WHERE issuer_id = :issuer_id AND observation_id = ANY (CAST(:ids AS uuid[]))"
                    ),
                    {"issuer_id": issuer_id, "ids": list(plan.close)},
                )
            if plan.insert:
                conn.execute(
                    text(
                        f"INSERT INTO cii.issuer_sic_observation ({_SIC_COLUMNS}) VALUES "
                        "(:observation_id, :issuer_id, :sic, :sic_description, :source, "
                        ":first_observed_at, :last_observed_at, :first_run_id, :last_run_id, "
                        ":is_current)"
                    ),
                    [vars(s) for s in plan.insert],
                )

    # --- decisions ------------------------------------------------------------------------

    def list_decisions(self, issuer_id: UUID) -> list[EligibilityDecision]:
        with self._db.transaction() as conn:
            rows = conn.execute(
                text(
                    f"SELECT {_DECISION_COLUMNS} FROM cii.issuer_eligibility_decision "
                    "WHERE issuer_id = :id ORDER BY decided_at, decision_id"
                ),
                {"id": issuer_id},
            ).all()
        return [_decision_from_row(row) for row in rows]

    def get_decision(self, decision_id: UUID) -> EligibilityDecision | None:
        with self._db.transaction() as conn:
            row = conn.execute(
                text(
                    f"SELECT {_DECISION_COLUMNS} FROM cii.issuer_eligibility_decision "
                    "WHERE decision_id = :id"
                ),
                {"id": decision_id},
            ).first()
        return _decision_from_row(row) if row is not None else None

    def append_decisions(self, writes: Sequence[DecisionWrite]) -> None:
        if not writes:
            return
        with self._db.transaction() as conn:
            for write in writes:
                self._append(conn, write)

    @staticmethod
    def _append(conn: Connection, write: DecisionWrite) -> None:
        d = write.decision
        conn.execute(
            text(
                "INSERT INTO cii.issuer_eligibility_decision (decision_id, issuer_id, "
                "classification, business_category, decision_basis, rules_version, rule_trace, "
                "reason_codes, evidence, rationale, decided_by, decided_at, "
                "supersedes_decision_id, discovery_run_id) VALUES (:decision_id, :issuer_id, "
                ":classification, :business_category, :decision_basis, :rules_version, "
                "CAST(:rule_trace AS jsonb), CAST(:reason_codes AS text[]), "
                "CAST(:evidence AS jsonb), :rationale, :decided_by, :decided_at, "
                ":supersedes_decision_id, :discovery_run_id)"
            ),
            {
                "decision_id": d.decision_id,
                "issuer_id": d.issuer_id,
                "classification": d.classification.value,
                "business_category": d.business_category.value,
                "decision_basis": d.decision_basis.value,
                "rules_version": d.rules_version,
                "rule_trace": _json([e.model_dump(mode="json") for e in d.rule_trace]),
                "reason_codes": list(d.reason_codes),
                "evidence": _json([e.model_dump(mode="json") for e in d.evidence]),
                "rationale": d.rationale,
                "decided_by": d.decided_by,
                "decided_at": d.decided_at,
                "supersedes_decision_id": d.supersedes_decision_id,
                "discovery_run_id": write.discovery_run_id,
            },
        )
        conn.execute(
            text(
                "UPDATE cii.issuer SET current_decision_id = :decision_id, "
                "classification = :classification, business_category = :business_category, "
                "updated_at = :decided_at, row_version = row_version + 1 "
                "WHERE issuer_id = :issuer_id"
            ),
            {
                "decision_id": d.decision_id,
                "classification": d.classification.value,
                "business_category": d.business_category.value,
                "decided_at": d.decided_at,
                "issuer_id": d.issuer_id,
            },
        )

    # --- relationships --------------------------------------------------------------------

    def list_relationships(self, issuer_id: UUID) -> list[RelationshipRecord]:
        with self._db.transaction() as conn:
            rows = conn.execute(
                text(
                    f"SELECT {_RELATIONSHIP_COLUMNS} FROM cii.issuer_relationship "
                    "WHERE subject_issuer_id = :id OR object_issuer_id = :id "
                    "ORDER BY recorded_at, relationship_id"
                ),
                {"id": issuer_id},
            ).all()
        return [_relationship_from_row(row) for row in rows]

    def list_confirmed_relationships(self) -> list[RelationshipRecord]:
        with self._db.transaction() as conn:
            rows = conn.execute(
                text(
                    f"SELECT {_RELATIONSHIP_COLUMNS} FROM cii.issuer_relationship "
                    "WHERE status = 'confirmed' ORDER BY recorded_at, relationship_id"
                )
            ).all()
        return [_relationship_from_row(row) for row in rows]

    def save_relationship(self, rec: RelationshipRecord) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                text(
                    f"INSERT INTO cii.issuer_relationship ({_RELATIONSHIP_COLUMNS}) VALUES "
                    "(:relationship_id, :subject, :object, :type, :effective_date, :basis, "
                    "CAST(:evidence AS jsonb), :status, :recorded_by, :recorded_at) "
                    "ON CONFLICT (subject_issuer_id, object_issuer_id, relationship_type) "
                    "DO UPDATE SET status = EXCLUDED.status, basis = EXCLUDED.basis, "
                    "evidence = EXCLUDED.evidence, effective_date = EXCLUDED.effective_date, "
                    "recorded_by = EXCLUDED.recorded_by, recorded_at = EXCLUDED.recorded_at"
                ),
                {
                    "relationship_id": rec.relationship_id,
                    "subject": rec.subject_issuer_id,
                    "object": rec.object_issuer_id,
                    "type": rec.relationship_type.value,
                    "effective_date": rec.effective_date,
                    "basis": rec.basis,
                    "evidence": _json(list(rec.evidence)),
                    "status": rec.status.value,
                    "recorded_by": rec.recorded_by,
                    "recorded_at": rec.recorded_at,
                },
            )

    # --- discovery runs -------------------------------------------------------------------

    def save_discovery_run(self, rec: DiscoveryRunRecord) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                text(
                    f"INSERT INTO cii.discovery_run ({_RUN_COLUMNS}) VALUES (:run_id, "
                    ":source_kind, :started_at, :finished_at, :status, :rules_version, "
                    "CAST(:discovery_config AS jsonb), CAST(:source_metadata AS jsonb), "
                    "CAST(:counts AS jsonb), :manifest, CAST(:error AS jsonb)) "
                    "ON CONFLICT (run_id) DO UPDATE SET finished_at = EXCLUDED.finished_at, "
                    "status = EXCLUDED.status, source_metadata = EXCLUDED.source_metadata, "
                    "counts = EXCLUDED.counts, "
                    "candidate_manifest_artifact_id = EXCLUDED.candidate_manifest_artifact_id, "
                    "error = EXCLUDED.error"
                ),
                {
                    "run_id": rec.run_id,
                    "source_kind": rec.source_kind.value,
                    "started_at": rec.started_at,
                    "finished_at": rec.finished_at,
                    "status": rec.status.value,
                    "rules_version": rec.rules_version,
                    "discovery_config": _json(rec.discovery_config),
                    "source_metadata": _json(rec.source_metadata),
                    "counts": _json(rec.counts),
                    "manifest": rec.candidate_manifest_artifact_id,
                    "error": _json(rec.error) if rec.error is not None else None,
                },
            )

    def get_discovery_run(self, run_id: UUID) -> DiscoveryRunRecord | None:
        with self._db.transaction() as conn:
            row = conn.execute(
                text(f"SELECT {_RUN_COLUMNS} FROM cii.discovery_run WHERE run_id = :id"),
                {"id": run_id},
            ).first()
        return _run_from_row(row) if row is not None else None

    # --- availability ---------------------------------------------------------------------

    def save_availability(self, run: StoredAvailabilityRun) -> None:
        r = run.result
        tracked = r.latest_tracked
        periodic = r.latest_periodic
        with self._db.transaction() as conn:
            conn.execute(
                text(
                    "INSERT INTO cii.availability_run (run_id, batch_id, issuer_id, "
                    "rules_version, check_time, window_tz, window_start_date, window_end_date, "
                    "submissions_artifact_id, companyfacts_artifact_id, tenk_count, "
                    "tenk_amendment_count, tenq_count, tenq_amendment_count, "
                    "eightk_selected_count, tenk_filing_dates, tenq_filing_dates, "
                    "eightk_filing_dates, latest_tracked_form, latest_tracked_filing_date, "
                    "latest_periodic_form, latest_periodic_filing_date, "
                    "latest_periodic_report_date, expected_coverage_status, "
                    "expected_coverage_detail, primary_download_status, download_tests, "
                    "companyfacts_status, core_concept_coverage, xbrl_coverage_ratio, "
                    "period_consistency_status, unit_consistency_status, data_tier, "
                    "published_tier, failure_reasons, run_status) VALUES (:run_id, :batch_id, "
                    ":issuer_id, :rules_version, :check_time, 'America/New_York', "
                    ":window_start_date, :window_end_date, :submissions_artifact_id, "
                    ":companyfacts_artifact_id, :tenk_count, :tenk_amendment_count, "
                    ":tenq_count, :tenq_amendment_count, :eightk_selected_count, "
                    "CAST(:tenk_dates AS date[]), CAST(:tenq_dates AS date[]), "
                    "CAST(:eightk_dates AS date[]), :tracked_form, :tracked_date, "
                    ":periodic_form, :periodic_date, :periodic_report_date, :coverage_status, "
                    "CAST(:detail AS jsonb), :download_status, CAST(:download_tests AS jsonb), "
                    ":companyfacts_status, CAST(:coverage AS jsonb), :ratio, :period_status, "
                    ":unit_status, :data_tier, :published_tier, CAST(:reasons AS text[]), "
                    ":run_status)"
                ),
                {
                    "run_id": r.run_id,
                    "batch_id": run.batch_id,
                    "issuer_id": r.issuer_id,
                    "rules_version": r.rules_version,
                    "check_time": r.check_time,
                    "window_start_date": r.window_start_date,
                    "window_end_date": r.window_end_date,
                    "submissions_artifact_id": run.submissions_artifact_id,
                    "companyfacts_artifact_id": run.companyfacts_artifact_id,
                    "tenk_count": r.tenk_count,
                    "tenk_amendment_count": r.tenk_amendment_count,
                    "tenq_count": r.tenq_count,
                    "tenq_amendment_count": r.tenq_amendment_count,
                    "eightk_selected_count": r.eightk_selected_count,
                    "tenk_dates": list(r.tenk_filing_dates),
                    "tenq_dates": list(r.tenq_filing_dates),
                    "eightk_dates": list(r.eightk_filing_dates),
                    "tracked_form": tracked.form if tracked else None,
                    "tracked_date": tracked.filing_date if tracked else None,
                    "periodic_form": periodic.form if periodic else None,
                    "periodic_date": periodic.filing_date if periodic else None,
                    "periodic_report_date": periodic.report_date if periodic else None,
                    "coverage_status": r.expected_coverage.status.value,
                    "detail": _json(_availability_detail(run)),
                    "download_status": r.primary_download_status.value,
                    "download_tests": _json([t.model_dump(mode="json") for t in r.download_tests]),
                    "companyfacts_status": r.companyfacts_status.value,
                    "coverage": _json([c.model_dump(mode="json") for c in r.core_concept_coverage]),
                    "ratio": r.xbrl_coverage_ratio,
                    "period_status": r.period_consistency_status.value,
                    "unit_status": r.unit_consistency_status.value,
                    "data_tier": r.data_tier.value if r.data_tier else None,
                    "published_tier": r.published_tier.value,
                    "reasons": [reason.value for reason in r.failure_reasons],
                    "run_status": r.run_status,
                },
            )

    def latest_availability(self, issuer_id: UUID) -> StoredAvailabilityRun | None:
        return self._latest(issuer_id, succeeded_only=False)

    def latest_successful_availability(self, issuer_id: UUID) -> StoredAvailabilityRun | None:
        return self._latest(issuer_id, succeeded_only=True)

    def _latest(self, issuer_id: UUID, *, succeeded_only: bool) -> StoredAvailabilityRun | None:
        with self._db.transaction() as conn:
            row = conn.execute(
                text(
                    f"SELECT {_AVAILABILITY_COLUMNS} FROM cii.availability_run a "
                    "JOIN cii.issuer i ON i.issuer_id = a.issuer_id "
                    "WHERE a.issuer_id = :id "
                    "AND (NOT CAST(:succeeded_only AS boolean) OR a.run_status = 'succeeded') "
                    "ORDER BY a.check_time DESC, a.created_at DESC LIMIT 1"
                ),
                {"id": issuer_id, "succeeded_only": succeeded_only},
            ).first()
        return _availability_from_row(row) if row is not None else None


def _alias_sort(a: AliasRecord) -> tuple[str, str, str]:
    return (
        a.alias_type,
        a.sec_valid_from.isoformat() if a.sec_valid_from else "",
        a.normalized_name,
    )


# --- read model (v_catalogue) -------------------------------------------------------------

_CATALOGUE_COLUMNS = (
    "issuer_id, cik, current_name, classification, business_category, us_domiciled, "
    "incorporation_jurisdiction, incorporation_country, business_address_country, "
    "sec_reporting_status, exchange_listing_status, filer_category, fiscal_year_end_mmdd, "
    "tickers, exchanges, published_tier, data_tier, last_success_at, last_attempt_at, "
    "last_attempt_status, latest_tracked_form, latest_tracked_filing_date, tenk_count, "
    "tenk_amendment_count, tenq_count, tenq_amendment_count, eightk_selected_count, "
    "tenk_filing_dates, tenq_filing_dates, eightk_filing_dates, xbrl_coverage_ratio, "
    "companyfacts_status, core_concept_coverage, failure_reasons, indexed_filing_count, "
    "active_fact_count, research_readiness"
)


def _dates(values: Any) -> tuple[date, ...]:
    return tuple(values or ())


def catalogue_row_from_mapping(m: Any) -> CatalogueRow:
    ratio = m["xbrl_coverage_ratio"]
    return CatalogueRow(
        issuer_id=m["issuer_id"],
        cik=m["cik"],
        current_name=m["current_name"],
        classification=IndustryClassification(m["classification"]),
        business_category=BusinessCategory(m["business_category"]),
        us_domiciled=m["us_domiciled"],
        incorporation_jurisdiction=m["incorporation_jurisdiction"],
        incorporation_country=m["incorporation_country"],
        business_address_country=m["business_address_country"],
        sec_reporting_status=SecReportingStatus(m["sec_reporting_status"]),
        exchange_listing_status=ExchangeListingStatus(m["exchange_listing_status"]),
        filer_category=m["filer_category"],
        fiscal_year_end_mmdd=m["fiscal_year_end_mmdd"],
        tickers=tuple(sorted(m["tickers"] or ())),
        exchanges=tuple(sorted(m["exchanges"] or ())),
        published_tier=PublishedTier(m["published_tier"]) if m["published_tier"] else None,
        data_tier=DataTier(m["data_tier"]) if m["data_tier"] else None,
        last_success_at=m["last_success_at"],
        last_attempt_at=m["last_attempt_at"],
        last_attempt_status=m["last_attempt_status"],
        latest_tracked_form=m["latest_tracked_form"],
        latest_tracked_filing_date=m["latest_tracked_filing_date"],
        tenk_count=int(m["tenk_count"]),
        tenk_amendment_count=int(m["tenk_amendment_count"]),
        tenq_count=int(m["tenq_count"]),
        tenq_amendment_count=int(m["tenq_amendment_count"]),
        eightk_selected_count=int(m["eightk_selected_count"]),
        tenk_filing_dates=_dates(m["tenk_filing_dates"]),
        tenq_filing_dates=_dates(m["tenq_filing_dates"]),
        eightk_filing_dates=_dates(m["eightk_filing_dates"]),
        xbrl_coverage_ratio=Decimal(ratio) if ratio is not None else None,
        companyfacts_status=(
            CompanyFactsStatus(m["companyfacts_status"]) if m["companyfacts_status"] else None
        ),
        core_concept_coverage=tuple(
            ConceptCoverage.model_validate(c) for c in m["core_concept_coverage"] or []
        ),
        failure_reasons=tuple(AvailabilityReason(r) for r in m["failure_reasons"] or []),
        indexed_filing_count=int(m["indexed_filing_count"] or 0),
        active_fact_count=int(m["active_fact_count"] or 0),
        research_readiness=str(m["research_readiness"]),
    )


class PostgresCatalogueReadModel:
    """``CatalogueReadModel`` over the view ``cii.v_catalogue`` (E §3.12)."""

    def __init__(self, db: TransactionalDatabase) -> None:
        self._db = db

    def rows(self) -> list[CatalogueRow]:
        with self._db.transaction() as conn:
            rows = conn.execute(
                text(f"SELECT {_CATALOGUE_COLUMNS} FROM cii.v_catalogue ORDER BY cik")
            ).all()
        return [catalogue_row_from_mapping(row._mapping) for row in rows]

    def row(self, issuer_id: UUID) -> CatalogueRow | None:
        with self._db.transaction() as conn:
            found = conn.execute(
                text(f"SELECT {_CATALOGUE_COLUMNS} FROM cii.v_catalogue WHERE issuer_id = :id"),
                {"id": issuer_id},
            ).first()
        return catalogue_row_from_mapping(found._mapping) if found is not None else None


__all__ = [
    "PostgresCatalogueReadModel",
    "PostgresCatalogueRepository",
    "catalogue_row_from_mapping",
]
