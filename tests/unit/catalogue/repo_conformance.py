"""One conformance suite for ``CatalogueRepository`` (in memory here, PostgreSQL in integration).

Subclasses provide the ``repo`` fixture. The suite never relies on implementation details: only
on the ``CatalogueRepository`` Protocol and the semantics stated in ``cii/catalogue/repo.py``.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from uuid import UUID

import pytest

from cii.catalogue.models import (
    AliasRecord,
    DecisionWrite,
    DiscoveryRunRecord,
    RelationshipRecord,
    SicObservationRecord,
    SicPlan,
    StoredAvailabilityRun,
    TickerObservationRecord,
    TickerPlan,
)
from cii.catalogue.repo import CatalogueRepository
from cii.contracts.enums import (
    BusinessCategory,
    DecisionBasis,
    DiscoverySourceKind,
    ExpectedCoverageStatus,
    IndustryClassification,
    PublishedTier,
    RelationshipStatus,
    RelationshipType,
    RunLifecycleStatus,
    SecReportingStatus,
)
from cii.contracts.errors import StorageError
from cii.contracts.issuer import EligibilityDecision, EvidenceRef, RuleTraceEntry
from tests.unit.catalogue.support import NOW, availability_result, cik, issuer_record


def decision(issuer_id: UUID, n: int, **kwargs: object) -> EligibilityDecision:
    values: dict[str, object] = {
        "decision_id": UUID(int=1000 + n),
        "issuer_id": issuer_id,
        "classification": IndustryClassification.core,
        "business_category": BusinessCategory.plastics_resins_elastomers,
        "decision_basis": DecisionBasis.rule,
        "rules_version": "1.1.0-proposed",
        "rule_trace": [
            RuleTraceEntry(rule_id="SIC_DEFAULT", inputs={"sic": "2821"}, outcome="core")
        ],
        "reason_codes": ["SIC_DEFAULT_CORE"],
        "evidence": [EvidenceRef(kind="sic", note="SIC 2821")],
        "rationale": None,
        "decided_by": "system:rules@1.1.0-proposed",
        "decided_at": NOW + timedelta(minutes=n),
        "supersedes_decision_id": None,
    }
    values.update(kwargs)
    return EligibilityDecision(**values)  # type: ignore[arg-type]


class CatalogueRepositoryConformance:
    @pytest.fixture
    def repo(self) -> CatalogueRepository:  # pragma: no cover - overridden
        raise NotImplementedError

    def test_issuer_round_trip_and_lookup_by_cik(self, repo: CatalogueRepository) -> None:
        rec = issuer_record(
            cik(1001),
            "Alpha Polymers Inc",
            incorporation_code="DE",
            incorporation_jurisdiction="Delaware",
            incorporation_country="US",
            us_domiciled=True,
            domicile_rule_version="domicile.v1+header_fallback",
            sec_reporting_status=SecReportingStatus.active,
            last_periodic_filing_date=date(2026, 11, 1),
            fiscal_year_end_mmdd="1231",
        )
        repo.save_issuer(rec)
        assert repo.get_issuer(rec.issuer_id) == rec
        assert repo.find_issuer_by_cik(cik(1001)) == rec
        assert repo.find_issuer_by_cik(cik(9999)) is None
        assert [i.cik for i in repo.list_issuers()] == [cik(1001)]

    def test_save_issuer_never_changes_the_denormalized_decision_columns(
        self, repo: CatalogueRepository
    ) -> None:
        rec = issuer_record(cik(1002))
        repo.save_issuer(rec)
        d = decision(rec.issuer_id, 1)
        repo.append_decisions([DecisionWrite(decision=d)])
        repo.save_issuer(
            replace(
                rec,
                current_name="Renamed Co",
                classification=IndustryClassification.excluded,
                last_seen_at=NOW + timedelta(days=1),
                first_seen_at=NOW + timedelta(days=1),
            )
        )
        stored = repo.get_issuer(rec.issuer_id)
        assert stored is not None
        assert stored.current_name == "Renamed Co"
        assert stored.classification is IndustryClassification.core
        assert stored.current_decision_id == d.decision_id
        assert stored.first_seen_at == NOW  # first observation is kept

    def test_location_codes_cover_us_states_only(self, repo: CatalogueRepository) -> None:
        delaware = repo.location_code("DE")
        assert delaware is not None and delaware.is_us_state_or_dc and delaware.iso_country == "US"
        puerto_rico = repo.location_code("PR")
        assert puerto_rico is not None and puerto_rico.is_us_territory
        assert not puerto_rico.is_us_state_or_dc
        assert repo.location_code("X1") is None  # foreign codes are not seeded

    def test_aliases_are_idempotent_and_refresh_last_observed(
        self, repo: CatalogueRepository
    ) -> None:
        rec = issuer_record(cik(1003))
        repo.save_issuer(rec)
        alias = AliasRecord(
            issuer_id=rec.issuer_id,
            alias_type="former_name",
            name="Old Name Corp",
            normalized_name="OLD NAME CORP",
            sec_valid_from=date(2001, 1, 1),
            sec_valid_to=date(2010, 1, 1),
            source="submissions_api",
            first_observed_at=NOW,
            last_observed_at=NOW,
        )
        current = replace(
            alias,
            alias_type="current_name",
            name="New Name Inc",
            normalized_name="NEW NAME INC",
            sec_valid_from=None,
            sec_valid_to=None,
        )
        repo.save_aliases([alias, current])
        later = NOW + timedelta(days=2)
        repo.save_aliases([replace(alias, last_observed_at=later, first_observed_at=later)])
        repo.save_aliases([replace(current, last_observed_at=later, first_observed_at=later)])
        rows = repo.list_aliases(rec.issuer_id)
        assert len(rows) == 2
        by_type = {r.alias_type: r for r in rows}
        assert by_type["former_name"].first_observed_at == NOW
        assert by_type["former_name"].last_observed_at == later
        assert by_type["current_name"].last_observed_at == later

    def test_ticker_plan_touches_closes_and_inserts(self, repo: CatalogueRepository) -> None:
        rec = issuer_record(cik(1004))
        repo.save_issuer(rec)
        first = TickerObservationRecord(
            observation_id=UUID(int=501),
            issuer_id=rec.issuer_id,
            ticker="ALP",
            exchange="NYSE",
            source="submissions_api",
            first_observed_at=NOW,
            last_observed_at=NOW,
            is_current=True,
        )
        second = replace(first, observation_id=UUID(int=502), ticker="ALPP", exchange=None)
        repo.apply_ticker_plan(
            rec.issuer_id, TickerPlan(touch=(), close=(), insert=(first, second), observed_at=NOW)
        )
        later = NOW + timedelta(days=1)
        third = replace(
            first,
            observation_id=UUID(int=503),
            ticker="ALPX",
            first_observed_at=later,
            last_observed_at=later,
        )
        repo.apply_ticker_plan(
            rec.issuer_id,
            TickerPlan(
                touch=(first.observation_id,),
                close=(second.observation_id,),
                insert=(third,),
                observed_at=later,
            ),
        )
        rows = {t.observation_id: t for t in repo.list_ticker_observations(rec.issuer_id)}
        assert rows[first.observation_id].last_observed_at == later
        assert rows[first.observation_id].is_current
        assert not rows[second.observation_id].is_current
        assert rows[second.observation_id].last_observed_at == NOW  # closed at its last observation
        assert rows[third.observation_id].is_current

    def test_sic_plan_records_run_ids(self, repo: CatalogueRepository) -> None:
        rec = issuer_record(cik(1005))
        repo.save_issuer(rec)
        run = DiscoveryRunRecord(
            run_id=UUID(int=700),
            source_kind=DiscoverySourceKind.submissions_api,
            status=RunLifecycleStatus.running,
            rules_version="1.1.0-proposed",
            started_at=NOW,
            discovery_config={"dry_run": False},
        )
        repo.save_discovery_run(run)
        obs = SicObservationRecord(
            observation_id=UUID(int=601),
            issuer_id=rec.issuer_id,
            sic="2821",
            sic_description="Plastics",
            source="submissions_api",
            first_observed_at=NOW,
            last_observed_at=NOW,
            first_run_id=None,
            last_run_id=None,
            is_current=True,
        )
        repo.apply_sic_plan(
            rec.issuer_id, SicPlan(touch=(), close=(), insert=(obs,), observed_at=NOW, run_id=None)
        )
        later = NOW + timedelta(days=7)
        repo.apply_sic_plan(
            rec.issuer_id,
            SicPlan(
                touch=(obs.observation_id,),
                close=(),
                insert=(),
                observed_at=later,
                run_id=run.run_id,
            ),
        )
        (row,) = repo.list_sic_observations(rec.issuer_id)
        assert row.last_observed_at == later and row.last_run_id == run.run_id
        assert row.first_run_id is None and row.is_current

    def test_decisions_are_appended_and_supersede(self, repo: CatalogueRepository) -> None:
        rec = issuer_record(cik(1006))
        repo.save_issuer(rec)
        first = decision(rec.issuer_id, 1)
        second = decision(
            rec.issuer_id,
            2,
            classification=IndustryClassification.adjacent,
            business_category=BusinessCategory.paints_coatings,
            decision_basis=DecisionBasis.manual,
            rationale="Reviewed the latest 10-K business description.",
            decided_by="reviewer:alice",
            supersedes_decision_id=first.decision_id,
            evidence=[EvidenceRef(kind="reviewer_note", note="Item 1 describes coatings")],
        )
        repo.append_decisions([DecisionWrite(decision=first)])
        repo.append_decisions([DecisionWrite(decision=second)])
        assert repo.list_decisions(rec.issuer_id) == [first, second]
        assert repo.get_decision(second.decision_id) == second
        stored = repo.get_issuer(rec.issuer_id)
        assert stored is not None
        assert stored.classification is IndustryClassification.adjacent
        assert stored.business_category is BusinessCategory.paints_coatings
        assert stored.current_decision_id == second.decision_id

    def test_append_decisions_is_all_or_nothing(self, repo: CatalogueRepository) -> None:
        rec = issuer_record(cik(1007))
        repo.save_issuer(rec)
        good = decision(rec.issuer_id, 1)
        orphan = decision(UUID(int=424242), 2)  # unknown issuer
        with pytest.raises(StorageError):
            repo.append_decisions([DecisionWrite(decision=good), DecisionWrite(decision=orphan)])
        assert repo.list_decisions(rec.issuer_id) == []
        stored = repo.get_issuer(rec.issuer_id)
        assert stored is not None and stored.current_decision_id is None

    def test_relationships_upsert_by_subject_object_type(self, repo: CatalogueRepository) -> None:
        a, b = issuer_record(cik(1008)), issuer_record(cik(1009))
        repo.save_issuer(a)
        repo.save_issuer(b)
        rel = RelationshipRecord(
            relationship_id=UUID(int=801),
            subject_issuer_id=a.issuer_id,
            object_issuer_id=b.issuer_id,
            relationship_type=RelationshipType.merged_into,
            status=RelationshipStatus.proposed,
            basis="detected",
            recorded_by="system",
            recorded_at=NOW,
        )
        repo.save_relationship(rel)
        repo.save_relationship(
            replace(rel, relationship_id=UUID(int=802), status=RelationshipStatus.confirmed)
        )
        (stored,) = repo.list_relationships(b.issuer_id)
        assert stored.relationship_id == rel.relationship_id
        assert stored.status is RelationshipStatus.confirmed
        assert repo.list_relationships(a.issuer_id) == [stored]

    def test_confirmed_relationships_lists_only_confirmed_records(
        self, repo: CatalogueRepository
    ) -> None:
        a, b, c = issuer_record(cik(1010)), issuer_record(cik(1011)), issuer_record(cik(1012))
        for rec in (a, b, c):
            repo.save_issuer(rec)
        base = RelationshipRecord(
            relationship_id=UUID(int=811),
            subject_issuer_id=a.issuer_id,
            object_issuer_id=b.issuer_id,
            relationship_type=RelationshipType.co_registrant_with,
            status=RelationshipStatus.confirmed,
            basis="manual",
            recorded_by="owner",
            recorded_at=NOW,
        )
        repo.save_relationship(base)
        repo.save_relationship(
            replace(
                base,
                relationship_id=UUID(int=812),
                object_issuer_id=c.issuer_id,
                status=RelationshipStatus.proposed,
            )
        )
        repo.save_relationship(
            replace(
                base,
                relationship_id=UUID(int=813),
                subject_issuer_id=c.issuer_id,
                relationship_type=RelationshipType.duplicate_of,
                status=RelationshipStatus.rejected,
            )
        )
        assert [r.relationship_id for r in repo.list_confirmed_relationships()] == [UUID(int=811)]

    def test_discovery_run_round_trip(self, repo: CatalogueRepository) -> None:
        run = DiscoveryRunRecord(
            run_id=UUID(int=901),
            source_kind=DiscoverySourceKind.submissions_api,
            status=RunLifecycleStatus.running,
            rules_version="1.1.0-proposed",
            started_at=NOW,
            discovery_config={"sic_range": [2800, 2899], "dry_run": False},
        )
        repo.save_discovery_run(run)
        done = replace(
            run,
            status=RunLifecycleStatus.partial,
            finished_at=NOW + timedelta(minutes=5),
            counts={"scanned": 3, "excluded_by_sic": {"7372": 1}},
        )
        repo.save_discovery_run(done)
        assert repo.get_discovery_run(run.run_id) == done
        assert repo.get_discovery_run(UUID(int=902)) is None

    def test_latest_availability_and_latest_success(self, repo: CatalogueRepository) -> None:
        rec = issuer_record(cik(1010))
        repo.save_issuer(rec)
        older = availability_result(
            rec.issuer_id, rec.cik, run_id=UUID(int=1101), check_time=NOW - timedelta(days=2)
        )
        newer_failed = availability_result(
            rec.issuer_id,
            rec.cik,
            run_id=UUID(int=1102),
            check_time=NOW,
            run_status="failed",
            tier=PublishedTier.C,
        )
        assert repo.latest_availability(rec.issuer_id) is None
        repo.save_availability(StoredAvailabilityRun(result=older, batch_id=UUID(int=1200)))
        repo.save_availability(StoredAvailabilityRun(result=newer_failed))
        latest = repo.latest_availability(rec.issuer_id)
        success = repo.latest_successful_availability(rec.issuer_id)
        assert latest is not None and latest.result == newer_failed
        assert success is not None and success.result == older
        assert success.batch_id == UUID(int=1200)
        assert success.result.expected_coverage.status is ExpectedCoverageStatus.current
