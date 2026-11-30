"""LIN-02 calculation lineage on the synthetic reference issuer (N §4 LIN-02; H §11.6).

Every v1 metric computed for the hand-computed reference issuer must replay from its stored
facts to the identical value and ``calc_key``, and every input fact must be found in the stored
Company Facts snapshot. Tampering with any link of that chain must be detected. Synthetic data.
"""

from __future__ import annotations

import io
import json
from collections.abc import Iterable
from decimal import Decimal
from typing import Any, BinaryIO
from uuid import UUID

import pytest

from cii.contracts.calc import MetricDefinition
from cii.contracts.enums import CalcStatus, ErrorCode
from cii.contracts.errors import StorageError
from cii.contracts.facts import FinancialFact
from cii.finance.lineage import CalculationLineageVerifier, replay_value, snapshot_contains
from cii.finance.repo import InMemoryCalculationRepository
from tests.fakes.finance import SNAPSHOT_ARTIFACT
from tests.unit.finance.test_engine_metrics import CASES
from tests.unit.finance.world import LATEST_FY, World, catalogue, standard_world


def companyfacts_bytes(facts: Iterable[FinancialFact]) -> bytes:
    """A Company Facts document (SEC shape) holding every fact; integral values only."""
    document: dict[str, Any] = {"cik": 900001, "entityName": "Synthetic", "facts": {}}
    for fact in facts:
        assert fact.value_numeric == fact.value_numeric.to_integral_value()
        item: dict[str, Any] = {
            "end": fact.period_end.isoformat(),
            "val": int(fact.value_numeric),
            "accn": fact.accession_number,
            "fy": fact.reported_fiscal_year,
            "fp": fact.reported_fiscal_period,
            "form": fact.form,
            "filed": fact.filed_date.isoformat(),
        }
        if fact.period_start is not None:
            item["start"] = fact.period_start.isoformat()
        concept = (
            document["facts"]
            .setdefault(fact.taxonomy, {})
            .setdefault(fact.tag, {"label": fact.tag, "units": {}})
        )
        concept["units"].setdefault(fact.unit, []).append(item)
    return json.dumps(document).encode("utf-8")


class SnapshotStore:
    """The part of ``ArtifactRegistry`` the verifier reads."""

    def __init__(self, blobs: dict[UUID, bytes], *, corrupt: bool = False) -> None:
        self.blobs = blobs
        self.corrupt = corrupt

    def open_bytes(self, artifact_id: UUID, *, verify: bool = False) -> BinaryIO:
        if self.corrupt and verify:
            raise StorageError(
                ErrorCode.STORE_HASH_MISMATCH, retryable=False, user_message="hash mismatch"
            )
        if artifact_id not in self.blobs:
            raise StorageError(ErrorCode.STORE_NOT_FOUND, retryable=False, user_message="missing")
        return io.BytesIO(self.blobs[artifact_id])


class FactsById:
    def __init__(self, world: World) -> None:
        self.world = world

    def get_fact(self, fact_id: UUID) -> FinancialFact | None:
        return next((f for f in self.world.facts.facts if f.fact_id == fact_id), None)


def setup(
    world: World | None = None, *, corrupt: bool = False
) -> tuple[World, InMemoryCalculationRepository, CalculationLineageVerifier]:
    world = world or standard_world()
    repository = InMemoryCalculationRepository()
    snapshot = SnapshotStore(
        {SNAPSHOT_ARTIFACT: companyfacts_bytes(world.facts.facts)}, corrupt=corrupt
    )
    verifier = CalculationLineageVerifier(
        catalogue=catalogue(),
        calculations=repository,
        facts=FactsById(world),
        artifacts=snapshot,  # type: ignore[arg-type]
    )
    return world, repository, verifier


@pytest.mark.parametrize(
    ("metric_id", "period"),
    [(case[0], case[1]) for case in CASES],
    ids=[f"{case[0]}-{case[1].kind}" for case in CASES],
)
def test_every_v1_metric_replays_from_stored_facts_and_snapshot(
    metric_id: str, period: Any
) -> None:
    world, repository, verifier = setup()
    result = world.calc(metric_id, period, engine=world.engine(repository=repository))
    lineage = verifier.verify(result)
    assert lineage.passed, lineage.failures()
    names = {check.name for check in lineage.checks}
    assert {"stored_row", "input_links", "replay_value", "calc_key", "definition_hash"} <= names
    assert any(name.startswith("snapshot:") for name in names)


def test_nested_metric_inputs_are_verified_recursively() -> None:
    world, repository, verifier = setup()
    result = world.calc("debt_to_equity_v1", engine=world.engine(repository=repository))
    lineage = verifier.verify(result)
    nested = [c for c in lineage.checks if c.name.startswith("nested:")]
    assert nested and all(c.passed for c in nested)
    assert "total_debt_v1" in nested[0].detail


def test_a_fact_changed_after_the_calculation_breaks_stored_fact_and_replay() -> None:
    world, repository, verifier = setup()
    result = world.calc("operating_margin_fy", engine=world.engine(repository=repository))
    world.replace("OperatingIncomeLoss", 151_000_000)  # the stored fact no longer matches
    failed = {check.name for check in verifier.verify(result).failures()}
    assert "replay_value" in failed
    assert any(name.startswith("stored_fact:") for name in failed)


def test_a_value_missing_from_the_snapshot_is_detected() -> None:
    world = standard_world()
    without = [f for f in world.facts.facts if f.tag != "Revenues"]
    repository = InMemoryCalculationRepository()
    verifier = CalculationLineageVerifier(
        catalogue=catalogue(),
        calculations=repository,
        facts=FactsById(world),
        artifacts=SnapshotStore({SNAPSHOT_ARTIFACT: companyfacts_bytes(without)}),  # type: ignore[arg-type]
    )
    result = world.calc("net_profit_margin_fy", engine=world.engine(repository=repository))
    failed = [c for c in verifier.verify(result).failures() if c.name.startswith("snapshot:")]
    assert failed and "absent" in failed[0].detail


def test_a_corrupt_snapshot_fails_every_snapshot_check() -> None:
    world, repository, verifier = setup(corrupt=True)
    result = world.calc("gross_margin_fy", engine=world.engine(repository=repository))
    snapshot_checks = [c for c in verifier.verify(result).checks if c.name.startswith("snapshot:")]
    assert snapshot_checks and not any(c.passed for c in snapshot_checks)


def test_a_result_without_value_keeps_a_reproducible_key_and_no_replay() -> None:
    world = standard_world()
    world.remove("Revenues")
    world, repository, verifier = setup(world)
    result = world.calc("gross_margin_fy", engine=world.engine(repository=repository))
    assert result.status is CalcStatus.not_computable
    lineage = verifier.verify(result)
    assert lineage.passed, lineage.failures()
    replay = next(c for c in lineage.checks if c.name == "replay_value")
    assert replay.detail.startswith("not applicable")


def test_an_unstored_calculation_fails_immediately() -> None:
    world, _, verifier = setup()
    result = world.calc("gross_margin_fy")  # stored in a different repository
    lineage = verifier.verify(result)
    assert not lineage.passed and [c.name for c in lineage.checks] == ["stored_row"]


class DriftedCatalogue:
    def __init__(self, metric_id: str) -> None:
        self.metric_id = metric_id

    def get(self, metric_id: str) -> MetricDefinition:
        metric = catalogue().get(metric_id)
        if metric_id == self.metric_id:
            return metric.model_copy(update={"definition": metric.definition + " (edited)"})
        return metric

    def list(self) -> list[MetricDefinition]:
        return catalogue().list()


def test_a_definition_changed_after_the_calculation_is_detected() -> None:
    world, repository, _ = setup()
    verifier = CalculationLineageVerifier(
        catalogue=DriftedCatalogue("gross_margin_fy"),
        calculations=repository,
        facts=FactsById(world),
        artifacts=SnapshotStore({SNAPSHOT_ARTIFACT: companyfacts_bytes(world.facts.facts)}),  # type: ignore[arg-type]
    )
    result = world.calc("gross_margin_fy", engine=world.engine(repository=repository))
    assert [c.name for c in verifier.verify(result).failures()] == ["definition_hash"]


def test_replay_is_independent_of_the_engine_and_never_divides_by_zero_or_negative() -> None:
    metric = catalogue().get("operating_margin_fy")
    roles = [item.role for item in metric.inputs]
    assert replay_value(metric, dict(zip(roles, [Decimal(150), Decimal(1000)], strict=True))) == (
        Decimal("0.15")
    )
    assert replay_value(metric, dict(zip(roles, [Decimal(1), Decimal(0)], strict=True))) is None
    assert replay_value(metric, dict(zip(roles, [Decimal(1), Decimal(-5)], strict=True))) is None
    assert replay_value(metric, {roles[0]: Decimal(1), roles[1]: None}) is None


def test_snapshot_matching_requires_the_exact_concept_period_accession_and_value() -> None:
    world = standard_world()
    fact = next(f for f in world.facts.facts if f.tag == "Revenues")
    document = json.loads(companyfacts_bytes([fact]), parse_float=Decimal)
    assert snapshot_contains(document, fact)
    assert not snapshot_contains(document, fact.model_copy(update={"value_numeric": Decimal(1)}))
    assert not snapshot_contains(document, fact.model_copy(update={"unit": "EUR"}))
    assert not snapshot_contains(
        document, fact.model_copy(update={"accession_number": "0000900001-99-000001"})
    )
    _ = LATEST_FY


# --- review fixes: the relational record, fact status, attribution and catalogue gaps ----------


def _tamper(repository: InMemoryCalculationRepository, calc_id: UUID, **changes: Any) -> None:
    """Rewrite a stored row in place, as a direct database edit would."""
    row = repository._by_id[calc_id].model_copy(update=changes)
    repository._by_id[calc_id] = row
    repository._by_key[row.calc_key] = row


def test_a_stored_value_edited_after_the_fact_fails_the_replay() -> None:
    world, repository, verifier = setup()
    result = world.calc("operating_margin_fy", engine=world.engine(repository=repository))
    _tamper(repository, result.calc_id, value=Decimal("0.16"))
    failed = {check.name for check in verifier.verify(result).failures()}
    assert failed == {"replay_value"}


def test_the_replay_reads_the_relational_input_rows_not_the_trace() -> None:
    from cii.finance.models import CalcInputLink

    world, repository, verifier = setup()
    result = world.calc("net_profit_margin_fy", engine=world.engine(repository=repository))
    links = repository._inputs[result.calc_id]
    other = next(f for f in world.facts.facts if f.tag == "Assets")
    swapped = CalcInputLink(role=links[0].role, fact_id=other.fact_id)
    repository._inputs[result.calc_id] = [swapped, *links[1:]]
    lineage = verifier.verify(result)
    failed = {check.name for check in lineage.failures()}
    assert {"input_links", "replay_value"} <= failed
    replay = next(c for c in lineage.checks if c.name == "replay_value")
    assert str(other.value_numeric) not in str(result.value)  # the swapped fact drove the replay
    assert "replayed" in replay.detail


def test_a_fact_conflicted_after_the_calculation_is_reported() -> None:
    from cii.contracts.enums import FactStatus

    world, repository, verifier = setup()
    result = world.calc("gross_margin_fy", engine=world.engine(repository=repository))
    world.facts.facts = [
        f.model_copy(update={"status": FactStatus.conflicted}) if f.tag == "CostOfRevenue" else f
        for f in world.facts.facts
    ]
    failed = [c for c in verifier.verify(result).failures() if c.name.startswith("fact_active:")]
    assert failed and "conflicted" in failed[0].detail


def test_a_snapshot_of_another_issuer_never_proves_membership() -> None:
    world = standard_world()
    fact = next(f for f in world.facts.facts if f.tag == "Revenues")
    document = json.loads(companyfacts_bytes([fact]), parse_float=Decimal)
    assert snapshot_contains(document, fact)
    assert not snapshot_contains({**document, "cik": 123}, fact)
    assert not snapshot_contains({k: v for k, v in document.items() if k != "cik"}, fact)


def test_a_metric_missing_from_the_catalogue_is_a_failed_check_not_a_crash() -> None:
    from cii.contracts.enums import ErrorCode as Code
    from cii.contracts.errors import CalculationError

    class Shrunk(DriftedCatalogue):
        def get(self, metric_id: str) -> MetricDefinition:
            if metric_id == "gross_margin_fy":
                raise CalculationError(Code.CALC_UNKNOWN_METRIC, retryable=False, user_message="x")
            return catalogue().get(metric_id)

    world, repository, _ = setup()
    verifier = CalculationLineageVerifier(
        catalogue=Shrunk("none"),
        calculations=repository,
        facts=FactsById(world),
        artifacts=SnapshotStore({SNAPSHOT_ARTIFACT: companyfacts_bytes(world.facts.facts)}),  # type: ignore[arg-type]
    )
    result = world.calc("gross_margin_fy", engine=world.engine(repository=repository))
    lineage = verifier.verify(result)
    assert [c.name for c in lineage.failures()] == ["metric_definition"]
