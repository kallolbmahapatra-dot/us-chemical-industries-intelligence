"""LIN-02 calculation lineage verification (N §4 LIN-02; H §11.6; M7 exit criterion).

LIN-02: *for a stored calculation, re-run it from the stored fact IDs → identical value and
``calc_key``; each input fact → source artifact → the stored Company Facts snapshot contains the
value.* ``CalculationLineageVerifier.verify`` checks exactly that, for one stored calculation, and
reports every check instead of stopping at the first failure:

1. ``stored_row`` — the calculation is stored under its ``calc_id`` with the same ``calc_key``;
2. ``input_links`` — the stored ``calculation_input`` rows name the same fact / input calculation
   per definition role as the trace;
3. ``stored_fact:<role>`` — every input fact recorded in the trace is stored under its
   ``fact_id`` with the same value, unit, concept, period, accession and source artifact;
4. ``snapshot:<role>`` — the fact's source artifact (the stored Company Facts snapshot) contains
   an item with that concept, unit, period, accession and value (read with ``Decimal``, never a
   binary float; the artifact's SHA-256 is verified on read);
5. ``nested:<role>`` — a metric input (e.g. ``total_debt_v1`` inside ``debt_to_equity_v1``) is
   itself verified recursively;
6. ``replay_value`` — the metric's expression is re-evaluated independently of the engine, from
   the **stored** facts only, in a precision-34 ``Decimal`` context, and must equal the stored
   value exactly (results without a value are reported as not applicable);
7. ``calc_key`` — recomputed from the stored references (conventions §2.2);
8. ``definition_hash`` — equals the hash of the metric definition in the loaded catalogue, so a
   definition change after the calculation is detected.

Known limit (reported, not hidden): request ``params`` are not persisted with a calculation, so a
``calc_key`` can only be recomputed for calculations without request params — which is every
call site in this repository (agents and API never pass params). The ``cii.scope.*`` params the
engine adds when no input is bound are reconstructed from the stored period.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from cii.contracts.calc import CalcInput, CalculationResult, ExpressionNode, MetricDefinition
from cii.contracts.enums import CalcStatus
from cii.contracts.errors import CIIError
from cii.contracts.facts import FinancialFact
from cii.contracts.ids import calc_key as compute_calc_key
from cii.finance.api import MetricCatalogue
from cii.finance.catalogue import definition_hash
from cii.finance.engine import SCOPE_PARAM_PREFIX
from cii.finance.repo import CalculationRepository
from cii.finance.rounding import arithmetic_context
from cii.finance.rules import RULES
from cii.registry.api import ArtifactRegistry

_VALUE_STATUSES = (CalcStatus.ok, CalcStatus.ok_with_warnings)
MAX_NESTING = 4


@runtime_checkable
class StoredFacts(Protocol):
    """``financial_fact`` rows by id (the composition root adapts the XBRL fact repository)."""

    def get_fact(self, fact_id: UUID) -> FinancialFact | None: ...


@dataclass(frozen=True, slots=True)
class LineageCheck:
    name: str
    passed: bool
    detail: str


@dataclass(frozen=True, slots=True)
class CalculationLineage:
    calc_id: UUID
    calc_key: str
    metric_id: str
    checks: tuple[LineageCheck, ...]

    @property
    def passed(self) -> bool:
        return all(check.passed for check in self.checks)

    def failures(self) -> list[LineageCheck]:
        return [check for check in self.checks if not check.passed]


def _same_fact(stored: FinancialFact, traced: FinancialFact) -> bool:
    return (
        stored.value_numeric == traced.value_numeric
        and stored.unit == traced.unit
        and stored.taxonomy == traced.taxonomy
        and stored.tag == traced.tag
        and stored.period_start == traced.period_start
        and stored.period_end == traced.period_end
        and stored.accession_number == traced.accession_number
        and stored.source_artifact_id == traced.source_artifact_id
        and stored.issuer_id == traced.issuer_id
    )


def snapshot_contains(document: Mapping[str, Any], fact: FinancialFact) -> bool:
    """Whether a parsed Company Facts document carries ``fact`` (concept, unit, period, value)."""
    concept = document.get("facts", {}).get(fact.taxonomy, {}).get(fact.tag, {})
    items = concept.get("units", {}).get(fact.unit, [])
    start = fact.period_start.isoformat() if fact.period_start else None
    for item in items:
        if (
            item.get("end") == fact.period_end.isoformat()
            and item.get("start") == start
            and item.get("accn") == fact.accession_number
            and "val" in item
            and Decimal(item["val"]) == fact.value_numeric
        ):
            return True
    return False


class _NoValue(Exception):
    """The replayed expression has no value (missing input, zero or forbidden denominator)."""


def _replay_tree(
    node: ExpressionNode | str, values: Mapping[str, Decimal | None], positive: bool
) -> Decimal:
    if isinstance(node, str):
        value = values.get(node)
        if value is None:
            raise _NoValue
        return value
    if node.op == "const":
        assert node.value is not None
        return node.value
    numbers = [_replay_tree(arg, values, positive) for arg in node.args]
    if node.op in ("identity",):
        return numbers[0]
    if node.op == "neg":
        return -numbers[0]
    if node.op == "add":
        return sum(numbers[1:], numbers[0])
    if node.op == "sub":
        result = numbers[0]
        for number in numbers[1:]:
            result -= number
        return result
    if node.op == "mul":
        result = numbers[0]
        for number in numbers[1:]:
            result *= number
        return result
    if node.op == "avg":
        return sum(numbers[1:], numbers[0]) / Decimal(len(numbers))
    if node.op == "div":
        numerator, denominator = numbers
        if denominator.is_zero() or (positive and denominator < 0):
            raise _NoValue
        return numerator / denominator
    raise ValueError(f"operator {node.op!r} cannot be replayed")


def replay_value(metric: MetricDefinition, values: Mapping[str, Decimal | None]) -> Decimal | None:
    """Independent re-evaluation of ``metric`` over input values by role (``None`` = missing)."""
    with localcontext(arithmetic_context()):
        if metric.expression.op == "rule":
            assert metric.expression.name is not None
            return RULES[metric.expression.name].apply(values).value
        try:
            return _replay_tree(
                metric.expression, values, "denominator_positive" in metric.constraints
            )
        except _NoValue:
            return None


class CalculationLineageVerifier:
    def __init__(
        self,
        *,
        catalogue: MetricCatalogue,
        calculations: CalculationRepository,
        facts: StoredFacts,
        artifacts: ArtifactRegistry,
    ) -> None:
        self._catalogue = catalogue
        self._calculations = calculations
        self._facts = facts
        self._artifacts = artifacts
        self._snapshots: dict[UUID, Mapping[str, Any] | None] = {}

    def verify(self, result: CalculationResult, *, depth: int = 0) -> CalculationLineage:
        checks: list[LineageCheck] = []
        add = checks.append
        stored = self._calculations.get(result.calc_id)
        add(
            LineageCheck(
                "stored_row",
                stored is not None and stored.calc_key == result.calc_key,
                "stored under calc_id with the same calc_key"
                if stored is not None
                else "no stored row",
            )
        )
        if stored is None:
            return CalculationLineage(
                result.calc_id, result.calc_key, result.metric_id, tuple(checks)
            )
        metric = self._catalogue.get(stored.metric_id)
        definition_roles = [item.role for item in metric.inputs]
        traced = {item.role: item for item in stored.trace.inputs}

        links = {link.role: link for link in self._calculations.inputs(stored.calc_id)}
        link_ok = True
        for role in definition_roles:
            item = traced.get(role)
            link = links.get(role)
            if item is None:
                link_ok = False
            elif item.fact is not None:
                link_ok &= link is not None and link.fact_id == item.fact.fact_id
            elif item.input_metric_id is not None:
                link_ok &= link is not None and link.input_calc_id is not None
            else:
                link_ok &= link is None  # missing input: no stored link
        add(LineageCheck("input_links", link_ok, f"{len(links)} stored input link(s)"))

        values: dict[str, Decimal | None] = {}
        for item in stored.trace.inputs:
            if item.fact is not None:
                self._check_fact(item, add)
        for role in definition_roles:
            item = traced.get(role)
            if item is None:
                values[role] = None
            elif item.fact is not None:
                stored_fact = self._facts.get_fact(item.fact.fact_id)
                values[role] = stored_fact.value_numeric if stored_fact is not None else None
            elif item.input_metric_id is not None and item.input_calc_key is not None:
                values[role] = self._nested(role, item, depth, add)
            else:
                values[role] = None

        if stored.status in _VALUE_STATUSES:
            replayed = replay_value(metric, values)
            add(
                LineageCheck(
                    "replay_value",
                    replayed is not None and replayed == stored.value,
                    f"replayed {replayed} vs stored {stored.value}",
                )
            )
        else:
            add(
                LineageCheck(
                    "replay_value",
                    True,
                    f"not applicable: status {stored.status.value} has no value",
                )
            )

        add(self._key_check(stored, traced, definition_roles))
        current = definition_hash(metric)
        add(
            LineageCheck(
                "definition_hash",
                current == stored.trace.definition_hash,
                "catalogue definition unchanged"
                if current == stored.trace.definition_hash
                else "the catalogue definition changed after this calculation",
            )
        )
        return CalculationLineage(stored.calc_id, stored.calc_key, stored.metric_id, tuple(checks))

    # --- helpers -------------------------------------------------------------------------------

    def _check_fact(self, item: CalcInput, add: Any) -> None:
        assert item.fact is not None
        stored_fact = self._facts.get_fact(item.fact.fact_id)
        same = stored_fact is not None and _same_fact(stored_fact, item.fact)
        add(
            LineageCheck(
                f"stored_fact:{item.role}",
                same,
                f"fact {item.fact.fact_id} {'matches' if same else 'differs or is absent'}",
            )
        )
        if stored_fact is None:
            add(LineageCheck(f"snapshot:{item.role}", False, "no stored fact"))
            return
        document = self._snapshot(stored_fact.source_artifact_id)
        if document is None:
            add(
                LineageCheck(
                    f"snapshot:{item.role}",
                    False,
                    f"snapshot {stored_fact.source_artifact_id} unreadable or corrupt",
                )
            )
            return
        found = snapshot_contains(document, stored_fact)
        add(
            LineageCheck(
                f"snapshot:{item.role}",
                found,
                f"{stored_fact.taxonomy}:{stored_fact.tag} {stored_fact.unit} "
                f"{stored_fact.period_end} {'present' if found else 'absent'} in snapshot",
            )
        )

    def _snapshot(self, artifact_id: UUID) -> Mapping[str, Any] | None:
        if artifact_id not in self._snapshots:
            document: Mapping[str, Any] | None = None
            try:
                with self._artifacts.open_bytes(artifact_id, verify=True) as handle:
                    parsed = json.loads(handle.read(), parse_float=Decimal)
                document = parsed if isinstance(parsed, dict) else None
            except (CIIError, ValueError):
                document = None
            self._snapshots[artifact_id] = document
        return self._snapshots[artifact_id]

    def _nested(self, role: str, item: CalcInput, depth: int, add: Any) -> Decimal | None:
        assert item.input_calc_key is not None
        inner = self._calculations.get_by_key(item.input_calc_key)
        if inner is None or depth >= MAX_NESTING:
            add(LineageCheck(f"nested:{role}", False, "input calculation not stored"))
            return None
        lineage = self.verify(inner, depth=depth + 1)
        add(
            LineageCheck(
                f"nested:{role}",
                lineage.passed,
                f"{inner.metric_id}: "
                + (
                    "all checks passed"
                    if lineage.passed
                    else ", ".join(c.name for c in lineage.failures())
                ),
            )
        )
        return inner.value if inner.status in _VALUE_STATUSES else None

    @staticmethod
    def _key_check(
        stored: CalculationResult, traced: Mapping[str, CalcInput], roles: list[str]
    ) -> LineageCheck:
        refs: list[tuple[str, UUID | str | None]] = []
        for role in roles:
            item = traced.get(role)
            if item is None:
                refs.append((role, None))
            elif item.input_metric_id is not None:
                refs.append((role, item.input_calc_key))
            else:
                refs.append((role, item.fact.fact_id if item.fact is not None else None))
        params: dict[str, str] = {}
        if all(ref is None for _, ref in refs):
            trace = stored.trace
            params = {
                f"{SCOPE_PARAM_PREFIX}issuer_id": str(stored.issuer_id),
                f"{SCOPE_PARAM_PREFIX}basis": stored.period_basis.value,
                f"{SCOPE_PARAM_PREFIX}period_start": (
                    trace.period_start.isoformat() if trace.period_start else ""
                ),
                f"{SCOPE_PARAM_PREFIX}period_end": trace.period_end.isoformat(),
            }
        key = compute_calc_key(
            metric_id=stored.metric_id,
            formula_version=stored.trace.formula_version,
            engine_version=stored.trace.engine_version,
            selection_policy=stored.trace.selection_policy.value,
            inputs=refs,
            params=params,
        )
        return LineageCheck(
            "calc_key",
            key == stored.calc_key,
            "recomputed from stored references"
            if key == stored.calc_key
            else "recomputed key differs (request params are not persisted)",
        )


__all__ = [
    "CalculationLineage",
    "CalculationLineageVerifier",
    "LineageCheck",
    "StoredFacts",
    "replay_value",
    "snapshot_contains",
]
