"""H §10.3 projection: every unit and item, deterministic ids, idempotent loads, conflicts, Decimal."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import pytest

from cii.contracts.enums import ErrorCode, FactSourceKind, FactStatus, PeriodType
from cii.contracts.errors import FactsError, StorageError
from cii.contracts.facts import ConceptProjection, FactQuery
from cii.contracts.filing import Filing
from cii.contracts.ids import dims_hash, fact_id_for, issuer_id_for
from cii.platform.clock import FixedClock
from cii.registry.api import FilingAccessionLookup
from cii.xbrl.companyfacts import parse_companyfacts_json, project_companyfacts
from cii.xbrl.concept_groups import default_projection, load_concept_groups
from cii.xbrl.repo import InMemoryFactRepository
from cii.xbrl.service import CompanyFactsService
from tests.fakes.catalogue import FakeFilingRegistry, FilingSpec, make_filing
from tests.fakes.xbrl import CompanyFactsBuilder, FactItem, companyfacts_json

CIK = "0000012345"
ISSUER = issuer_id_for(CIK)
ACC_2025 = f"{CIK}-26-000010"
ACC_2024 = f"{CIK}-25-000020"
SNAP_1 = UUID(int=11)
SNAP_2 = UUID(int=12)
T0 = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)
GROUPS = load_concept_groups()
PROJECTION = default_projection(GROUPS)


def builder() -> CompanyFactsBuilder:
    return CompanyFactsBuilder(CIK).add(
        FactItem(
            "us-gaap",
            "Revenues",
            "USD",
            date(2025, 12, 31),
            Decimal("1000.50"),
            ACC_2025,
            date(2026, 2, 15),
            start=date(2025, 1, 1),
            fy=2025,
            fp="FY",
            frame="CY2025",
        ),
        FactItem(
            "us-gaap",
            "Revenues",
            "USD",
            date(2024, 12, 31),
            Decimal(900),
            ACC_2025,
            date(2026, 2, 15),
            start=date(2024, 1, 1),
            fy=2025,
            fp="FY",
        ),
        FactItem(
            "us-gaap",
            "Revenues",
            "EUR",
            date(2025, 12, 31),
            Decimal(850),
            ACC_2025,
            date(2026, 2, 15),
            start=date(2025, 1, 1),
            fy=2025,
            fp="FY",
        ),
        FactItem("us-gaap", "Assets", "USD", date(2025, 12, 31), 7000, ACC_2025, date(2026, 2, 15)),
        FactItem(
            "dei", "EntityPublicFloat", "USD", date(2025, 6, 30), 123, ACC_2025, date(2026, 2, 15)
        ),
        FactItem(
            "us-gaap",
            "SomethingNotProjected",
            "USD",
            date(2025, 12, 31),
            1,
            ACC_2025,
            date(2026, 2, 15),
        ),
    )


def service(filings: FakeFilingRegistry | None = None) -> tuple[CompanyFactsService, FixedClock]:
    clock = FixedClock(T0)
    return CompanyFactsService(
        InMemoryFactRepository(), filings=filings, clock=clock, groups=GROUPS
    ), clock


def test_every_unit_and_item_of_projected_tags_becomes_one_fact() -> None:
    facts = project_companyfacts(
        ISSUER,
        builder().doc(),
        PROJECTION,
        source_artifact_id=SNAP_1,
        resolve_filing=lambda _a: None,
    )
    keys = sorted((f.taxonomy, f.tag, f.unit, f.period_end.isoformat()) for f in facts)
    assert keys == [
        ("dei", "EntityPublicFloat", "USD", "2025-06-30"),
        ("us-gaap", "Assets", "USD", "2025-12-31"),
        ("us-gaap", "Revenues", "EUR", "2025-12-31"),
        ("us-gaap", "Revenues", "USD", "2024-12-31"),
        ("us-gaap", "Revenues", "USD", "2025-12-31"),
    ]
    revenue = next(f for f in facts if f.tag == "Revenues" and f.unit == "USD" and f.frame)
    assert revenue.period_type is PeriodType.duration and revenue.duration_days == 365
    assert revenue.source_kind is FactSourceKind.companyfacts and revenue.dimensions == {}
    assert revenue.fact_id == fact_id_for(
        CIK,
        "us-gaap",
        "Revenues",
        "USD",
        date(2025, 1, 1),
        date(2025, 12, 31),
        ACC_2025,
        dims_hash({}),
    )
    assets = next(f for f in facts if f.tag == "Assets")
    assert assets.period_type is PeriodType.instant and assets.period_start is None
    assert assets.duration_days is None and assets.decimals is None
    assert all(f.status is FactStatus.active and f.source_artifact_id == SNAP_1 for f in facts)


def test_json_numbers_are_parsed_from_their_text_as_exact_decimals() -> None:
    exact = Decimal("123456789012345678.12")
    text = (
        CompanyFactsBuilder(CIK)
        .add(
            FactItem(
                "us-gaap",
                "Revenues",
                "USD",
                date(2025, 12, 31),
                exact,
                ACC_2025,
                date(2026, 2, 15),
                start=date(2025, 1, 1),
            ),
            FactItem(
                "us-gaap",
                "NetIncomeLoss",
                "USD",
                date(2025, 12, 31),
                Decimal("0.1"),
                ACC_2025,
                date(2026, 2, 15),
                start=date(2025, 1, 1),
            ),
        )
        .json_text()
    )
    assert "123456789012345678.12" in text
    doc = parse_companyfacts_json(text)
    facts = project_companyfacts(
        ISSUER, doc, PROJECTION, source_artifact_id=SNAP_1, resolve_filing=lambda _a: None
    )
    values = {f.tag: f.value_numeric for f in facts}
    assert values["Revenues"] == exact
    assert values["NetIncomeLoss"] == Decimal("0.1")
    assert all(type(v) is Decimal for v in values.values())


def test_a_malformed_document_is_a_facts_error() -> None:
    with pytest.raises(FactsError):
        parse_companyfacts_json(b'{"cik": 1, "facts": "not an object"}')
    with pytest.raises(FactsError):
        parse_companyfacts_json(b"{not json")


def test_items_that_cannot_be_stored_are_skipped_not_repaired() -> None:
    doc = (
        CompanyFactsBuilder(CIK)
        .add(
            FactItem(
                "us-gaap",
                "Revenues",
                "USD",
                date(2025, 12, 31),
                1,
                "bad-accession",
                date(2026, 2, 15),
                start=date(2025, 1, 1),
            ),
            FactItem(
                "us-gaap",
                "Revenues",
                "USD",
                date(2024, 12, 31),
                2,
                ACC_2025,
                date(2026, 2, 15),
                start=date(2025, 1, 1),
            ),  # end before start
        )
        .doc()
    )
    assert (
        project_companyfacts(
            ISSUER, doc, PROJECTION, source_artifact_id=SNAP_1, resolve_filing=lambda _a: None
        )
        == []
    )


def test_load_is_idempotent_and_refreshes_last_seen() -> None:
    svc, clock = service()
    doc = builder().doc()
    first = svc.load_companyfacts(
        ISSUER, companyfacts_json(doc, snapshot_artifact_id=SNAP_1), PROJECTION
    )
    assert (first.inserted, first.refreshed, first.conflicted) == (5, 0, 0)
    clock.advance(timedelta(days=1))
    second = svc.load_companyfacts(
        ISSUER, companyfacts_json(doc, snapshot_artifact_id=SNAP_2), PROJECTION
    )
    assert (second.inserted, second.refreshed, second.conflicted) == (0, 5, 0)
    assert second.source_artifact_id == SNAP_2
    facts = svc.query(FactQuery(issuer_id=ISSUER))
    assert len(facts) == 5 and {f.source_artifact_id for f in facts} == {SNAP_2}


def test_a_changed_value_under_the_same_key_is_conflicted_and_excluded() -> None:
    svc, _clock = service()
    svc.load_companyfacts(
        ISSUER, companyfacts_json(builder().doc(), snapshot_artifact_id=SNAP_1), PROJECTION
    )
    changed = CompanyFactsBuilder(CIK).add(
        FactItem("us-gaap", "Assets", "USD", date(2025, 12, 31), 7001, ACC_2025, date(2026, 2, 15))
    )
    summary = svc.load_companyfacts(
        ISSUER, companyfacts_json(changed.doc(), snapshot_artifact_id=SNAP_2), PROJECTION
    )
    assert summary.conflicted == 1
    active_assets = svc.query(FactQuery(issuer_id=ISSUER, tags=["Assets"]))
    assert active_assets == []
    (conflicted,) = svc.query(
        FactQuery(issuer_id=ISSUER, tags=["Assets"], status=FactStatus.conflicted)
    )
    assert conflicted.value_numeric == Decimal(7000)


def test_filing_id_is_resolved_when_the_accession_is_registered() -> None:
    filings = FakeFilingRegistry()
    registered = filings.add(
        make_filing(
            ISSUER,
            CIK,
            FilingSpec("10-K", date(2026, 2, 15), date(2025, 12, 31), accession=ACC_2025),
        )
    )
    doc = (
        CompanyFactsBuilder(CIK)
        .add(
            FactItem(
                "us-gaap", "Assets", "USD", date(2025, 12, 31), 1, ACC_2025, date(2026, 2, 15)
            ),
            FactItem(
                "us-gaap", "Assets", "USD", date(2024, 12, 31), 1, ACC_2024, date(2025, 2, 15)
            ),
        )
        .doc()
    )
    svc, _clock = service(filings)
    svc.load_companyfacts(ISSUER, companyfacts_json(doc, snapshot_artifact_id=SNAP_1), PROJECTION)
    by_accession = {f.accession_number: f.filing_id for f in svc.query(FactQuery(issuer_id=ISSUER))}
    assert by_accession == {ACC_2025: registered.filing_id, ACC_2024: None}


class _BatchedFilingRegistry(FakeFilingRegistry):
    """Also a ``FilingAccessionLookup``: records each batched read and refuses per-accession reads."""

    def __init__(self) -> None:
        super().__init__()
        self.lookups: list[list[str]] = []

    def filing_ids_by_accession(self, accessions: Sequence[str]) -> dict[str, UUID]:
        self.lookups.append(list(accessions))
        return {f.accession_number: f.filing_id for f in self.filings.values()
                if f.accession_number in accessions}

    def get_filing(self, ref: UUID | str) -> Filing:
        raise AssertionError(f"per-accession read of {ref}")


def test_a_batched_registry_resolves_every_accession_in_one_read() -> None:
    filings = _BatchedFilingRegistry()
    registered = filings.add(
        make_filing(
            ISSUER,
            CIK,
            FilingSpec("10-K", date(2026, 2, 15), date(2025, 12, 31), accession=ACC_2025),
        )
    )
    assert isinstance(filings, FilingAccessionLookup)
    doc = (
        CompanyFactsBuilder(CIK)
        .add(
            FactItem(
                "us-gaap", "Assets", "USD", date(2025, 12, 31), 1, ACC_2025, date(2026, 2, 15)
            ),
            FactItem(
                "us-gaap", "Assets", "USD", date(2024, 12, 31), 1, ACC_2024, date(2025, 2, 15)
            ),
            FactItem(
                "us-gaap", "Revenues", "USD", date(2025, 12, 31), 2, ACC_2025, date(2026, 2, 15),
                start=date(2025, 1, 1),
            ),
        )
        .doc()
    )
    svc, _clock = service(filings)
    svc.load_companyfacts(ISSUER, companyfacts_json(doc, snapshot_artifact_id=SNAP_1), PROJECTION)
    assert filings.lookups == [sorted([ACC_2024, ACC_2025])]  # once, each accession once
    by_accession = {f.accession_number: f.filing_id for f in svc.query(FactQuery(issuer_id=ISSUER))}
    assert by_accession == {ACC_2025: registered.filing_id, ACC_2024: None}


def test_a_failed_batched_read_leaves_the_links_unresolved_like_a_failed_single_read() -> None:
    class _Failing(_BatchedFilingRegistry):
        def filing_ids_by_accession(self, accessions: Sequence[str]) -> dict[str, UUID]:
            raise StorageError(ErrorCode.STORE_READ_FAILED, retryable=True,
                               user_message="The database is unavailable.")

    filings = _Failing()
    filings.add(
        make_filing(
            ISSUER,
            CIK,
            FilingSpec("10-K", date(2026, 2, 15), date(2025, 12, 31), accession=ACC_2025),
        )
    )
    svc, _clock = service(filings)
    summary = svc.load_companyfacts(
        ISSUER, companyfacts_json(builder().doc(), snapshot_artifact_id=SNAP_1), PROJECTION
    )
    assert summary.inserted > 0
    assert {f.filing_id for f in svc.query(FactQuery(issuer_id=ISSUER))} == {None}


def test_load_refuses_an_unregistered_snapshot_or_another_issuers_document() -> None:
    svc, _clock = service()
    doc = builder().doc()
    with pytest.raises(FactsError) as unregistered:
        svc.load_companyfacts(ISSUER, companyfacts_json(doc, snapshot_artifact_id=None), PROJECTION)
    assert unregistered.value.details["reason"] == "snapshot_not_registered"
    with pytest.raises(FactsError) as mismatch:
        svc.load_companyfacts(
            issuer_id_for("0000099999"),
            companyfacts_json(doc, snapshot_artifact_id=SNAP_1),
            PROJECTION,
        )
    assert mismatch.value.details["reason"] == "issuer_mismatch"


def test_custom_projection_limits_the_tags() -> None:
    projection = ConceptProjection(version="test", tags={"us-gaap": ["Assets"]})
    facts = project_companyfacts(
        ISSUER,
        builder().doc(),
        projection,
        source_artifact_id=SNAP_1,
        resolve_filing=lambda _a: None,
    )
    assert [f.tag for f in facts] == ["Assets"]
