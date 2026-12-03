"""One conformance suite for ``FactRepository`` (in memory here, PostgreSQL in integration)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import pytest

from cii.contracts.enums import FactSourceKind, FactStatus, PeriodType
from cii.contracts.facts import FactQuery, FinancialFact
from cii.contracts.ids import dims_hash, fact_id_for
from cii.xbrl.repo import FactRepository

T0 = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)
EMPTY = dims_hash({})


@dataclass
class FactEnv:
    repo: FactRepository
    reader: FactRepository  # read side (cii_app in PostgreSQL)
    issuer_id: UUID
    cik: str
    artifacts: tuple[UUID, UUID]


def make_fact(
    env: FactEnv,
    *,
    tag: str = "Revenues",
    unit: str = "USD",
    value: str = "1000",
    start: date | None = date(2025, 1, 1),
    end: date = date(2025, 12, 31),
    accession: str | None = None,
    filed: date = date(2026, 2, 15),
    artifact: int = 0,
    taxonomy: str = "us-gaap",
    frame: str | None = None,
) -> FinancialFact:
    accn = accession or f"{env.cik}-26-000001"
    return FinancialFact(
        fact_id=fact_id_for(env.cik, taxonomy, tag, unit, start, end, accn, EMPTY),
        issuer_id=env.issuer_id,
        cik=env.cik,
        taxonomy=taxonomy,
        tag=tag,
        is_custom_taxonomy=False,
        unit=unit,
        value_numeric=Decimal(value),
        decimals=None,
        period_type=PeriodType.duration if start else PeriodType.instant,
        period_start=start,
        period_end=end,
        duration_days=(end - start).days + 1 if start else None,
        reported_fiscal_year=2025,
        reported_fiscal_period="FY",
        form="10-K",
        filed_date=filed,
        accession_number=accn,
        filing_id=None,
        frame=frame,
        dimensions={},
        dims_hash=EMPTY,
        source_kind=FactSourceKind.companyfacts,
        source_artifact_id=env.artifacts[artifact],
        extraction_version="companyfacts_projection@1.0.0",
        status=FactStatus.active,
    )


class FactRepositoryConformance:
    @pytest.fixture
    def env(self) -> FactEnv:  # pragma: no cover - overridden
        raise NotImplementedError

    def test_insert_then_refresh_is_idempotent(self, env: FactEnv) -> None:
        facts = [make_fact(env), make_fact(env, tag="Assets", start=None, value="5000")]
        first = env.repo.upsert_companyfacts(facts, now=T0)
        assert (first.inserted, first.refreshed, first.conflicted) == (2, 0, 0)
        later = T0 + timedelta(days=1)
        again = [
            make_fact(env, artifact=1, frame="CY2025"),
            make_fact(env, tag="Assets", start=None, value="5000", artifact=1),
        ]
        second = env.repo.upsert_companyfacts(again, now=later)
        assert (second.inserted, second.refreshed, second.conflicted) == (0, 2, 0)
        stored = env.repo.get_stored(facts[0].fact_id)
        assert stored is not None
        assert stored.first_seen_at == T0 and stored.last_seen_at == later
        assert stored.first_source_artifact_id == env.artifacts[0]
        assert stored.fact.source_artifact_id == env.artifacts[1]
        assert stored.fact.frame == "CY2025"
        assert stored.fact.status is FactStatus.active

    def test_a_snapshot_counts_as_delivered_once_it_was_loaded(self, env: FactEnv) -> None:
        assert not env.repo.snapshot_delivered(env.issuer_id, env.artifacts[0])
        env.repo.upsert_companyfacts([make_fact(env)], now=T0)
        assert env.repo.snapshot_delivered(env.issuer_id, env.artifacts[0])
        assert not env.repo.snapshot_delivered(env.issuer_id, env.artifacts[1])
        env.repo.upsert_companyfacts([make_fact(env, artifact=1)], now=T0 + timedelta(days=1))
        assert env.repo.snapshot_delivered(env.issuer_id, env.artifacts[1])  # a refresh counts
        conflicting = make_fact(env, value="999", artifact=0)
        env.repo.upsert_companyfacts([conflicting], now=T0 + timedelta(days=2))
        assert env.repo.snapshot_delivered(env.issuer_id, env.artifacts[0])  # conflicted rows too
        other = UUID("00000000-0000-0000-0000-00000000ffff")
        assert not env.repo.snapshot_delivered(other, env.artifacts[0])

    def test_value_change_under_the_same_key_marks_the_fact_conflicted(self, env: FactEnv) -> None:
        env.repo.upsert_companyfacts([make_fact(env, value="1000")], now=T0)
        counts = env.repo.upsert_companyfacts(
            [make_fact(env, value="1001", artifact=1)], now=T0 + timedelta(days=1)
        )
        assert (counts.inserted, counts.refreshed, counts.conflicted) == (0, 0, 1)
        stored = env.repo.get_stored(make_fact(env).fact_id)
        assert stored is not None
        assert stored.fact.status is FactStatus.conflicted
        assert stored.fact.value_numeric == Decimal(1000)  # never silently replaced
        assert env.reader.query(FactQuery(issuer_id=env.issuer_id)) == []
        everything = env.reader.query(FactQuery(issuer_id=env.issuer_id, status=None))
        assert [f.status for f in everything] == [FactStatus.conflicted]

    def test_two_values_for_one_key_in_one_load_are_conflicted(self, env: FactEnv) -> None:
        counts = env.repo.upsert_companyfacts(
            [make_fact(env, value="7"), make_fact(env, value="8")], now=T0
        )
        assert (counts.inserted, counts.refreshed, counts.conflicted) == (0, 0, 1)
        same = env.repo.upsert_companyfacts(
            [make_fact(env, tag="Assets", start=None, value="9")] * 2, now=T0
        )
        assert (same.inserted, same.refreshed, same.conflicted) == (1, 0, 0)

    def test_decimal_values_round_trip_exactly(self, env: FactEnv) -> None:
        exact = "123456789012345678.123456789"
        env.repo.upsert_companyfacts([make_fact(env, value=exact)], now=T0)
        (fact,) = env.reader.query(FactQuery(issuer_id=env.issuer_id))
        assert fact.value_numeric == Decimal(exact)
        assert isinstance(fact.value_numeric, Decimal)

    def test_query_filters_and_order(self, env: FactEnv) -> None:
        a1 = f"{env.cik}-26-000001"
        a2 = f"{env.cik}-25-000002"
        facts = [
            make_fact(env, tag="Revenues", accession=a1),
            make_fact(
                env,
                tag="Revenues",
                accession=a2,
                end=date(2024, 12, 31),
                start=date(2024, 1, 1),
                filed=date(2025, 2, 15),
            ),
            make_fact(env, tag="NetIncomeLoss", accession=a1, value="10"),
            make_fact(env, tag="Assets", start=None, accession=a1, value="99"),
            make_fact(env, tag="Revenues", unit="EUR", accession=a1, value="900"),
            make_fact(env, tag="EntityPublicFloat", taxonomy="dei", start=None, accession=a1),
        ]
        env.repo.upsert_companyfacts(facts, now=T0)
        q = env.reader.query
        assert len(q(FactQuery(issuer_id=env.issuer_id))) == 6
        revenues = q(FactQuery(issuer_id=env.issuer_id, tags=["Revenues"], unit="USD"))
        assert [f.period_end for f in revenues] == [date(2024, 12, 31), date(2025, 12, 31)]
        assert [f.tag for f in q(FactQuery(issuer_id=env.issuer_id, taxonomy="dei"))] == [
            "EntityPublicFloat"
        ]
        instants = q(FactQuery(issuer_id=env.issuer_id, period_type=PeriodType.instant))
        assert {f.tag for f in instants} == {"Assets", "EntityPublicFloat"}
        window = q(
            FactQuery(
                issuer_id=env.issuer_id,
                period_end_from=date(2025, 1, 1),
                period_end_to=date(2025, 12, 31),
                accession_number=a1,
                tags=["Revenues", "NetIncomeLoss"],
            )
        )
        assert [(f.tag, f.unit) for f in window] == [
            ("NetIncomeLoss", "USD"),
            ("Revenues", "EUR"),
            ("Revenues", "USD"),
        ]
        assert q(FactQuery(issuer_id=UUID(int=1))) == []
        assert env.repo.count_active(env.issuer_id) == 6
