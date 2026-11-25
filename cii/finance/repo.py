"""Persistence of calculations: ``calculation_result`` and ``calculation_input`` (E §3.7; F §5).

``cii.finance`` is the only writer of both tables (F §1). Rows are **insert-once by
``calc_key``**: the first insert wins, a repeated insert with the same key changes nothing and
returns the stored row, so repeated calls of ``calculate_metric`` return the same ``calc_id``.
``calculation_input`` rows are written only together with a new ``calculation_result`` row, one
per input bound to a fact or to another calculation (DDL ``ck_one_input``; an absent input has no
row -- it stays visible in the trace).

``citations`` have no column (E §3.7): a stored result is returned with ``citations = []`` and the
engine derives the citations again from the trace inputs through the filing registry. Status
``reasons`` have no column either: they are stored in ``trace`` and ``result.reasons`` is rebuilt
from ``trace.reasons`` on read.

Two implementations pass the same conformance suite: ``InMemoryCalculationRepository`` (plain
Python) and ``PostgresCalculationRepository`` (SQLAlchemy Core ``text()`` with bound parameters
only, inside ``TransactionalDatabase.transaction()``; ``INSERT ... ON CONFLICT (calc_key) DO
NOTHING`` and then a SELECT -- no unique-violation is ever caught). The application role
``cii_app`` may insert both tables (E §3.13).
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from sqlalchemy import text

from cii.contracts.calc import CalculationResult, CalculationTrace
from cii.contracts.data_warning import DataWarning
from cii.contracts.enums import CalcStatus, PeriodBasis
from cii.finance.models import CalcInputLink
from cii.platform.db import TransactionalDatabase


@runtime_checkable
class CalculationRepository(Protocol):
    def insert_once(
        self, result: CalculationResult, inputs: Sequence[CalcInputLink]
    ) -> CalculationResult:
        """Store ``result`` unless its ``calc_key`` exists; return the stored row either way."""
        ...

    def get_by_key(self, calc_key: str) -> CalculationResult | None: ...

    def get(self, calc_id: UUID) -> CalculationResult | None: ...

    def inputs(self, calc_id: UUID) -> list[CalcInputLink]:
        """The ``calculation_input`` rows of a calculation, ordered by role."""
        ...


def _stored(result: CalculationResult) -> CalculationResult:
    return result.model_copy(update={"citations": []}) if result.citations else result


def _validate_links(result: CalculationResult, inputs: Sequence[CalcInputLink]) -> None:
    roles = [link.role for link in inputs]
    if len(set(roles)) != len(roles):
        raise ValueError("calculation_input roles must be unique per calculation")
    known = {item.role for item in result.trace.inputs}
    if not set(roles) <= known:
        raise ValueError("every calculation_input role must be an input of the trace")


class InMemoryCalculationRepository:
    """Process-local repository with the same insert-once semantics as PostgreSQL."""

    def __init__(self) -> None:
        self._by_key: dict[str, CalculationResult] = {}
        self._by_id: dict[UUID, CalculationResult] = {}
        self._inputs: dict[UUID, list[CalcInputLink]] = {}

    def insert_once(
        self, result: CalculationResult, inputs: Sequence[CalcInputLink]
    ) -> CalculationResult:
        _validate_links(result, inputs)
        existing = self._by_key.get(result.calc_key)
        if existing is not None:
            return existing
        if result.calc_id in self._by_id:
            raise ValueError("calc_id already used by another calc_key")
        for link in inputs:
            if link.input_calc_id is not None and link.input_calc_id not in self._by_id:
                raise ValueError("input_calc_id must reference a stored calculation")
        stored = _stored(result)
        self._by_key[result.calc_key] = stored
        self._by_id[result.calc_id] = stored
        self._inputs[result.calc_id] = sorted(inputs, key=lambda link: link.role)
        return stored

    def get_by_key(self, calc_key: str) -> CalculationResult | None:
        return self._by_key.get(calc_key)

    def get(self, calc_id: UUID) -> CalculationResult | None:
        return self._by_id.get(calc_id)

    def inputs(self, calc_id: UUID) -> list[CalcInputLink]:
        return list(self._inputs.get(calc_id, []))

    def __len__(self) -> int:
        return len(self._by_key)


_COLUMNS = (
    "calc_id, calc_key, metric_id, formula_version, definition_hash, engine_version, issuer_id, "
    "period_basis, period_label, period_start, period_end, selection_policy, value, unit, status, "
    "warnings, trace"
)
_INSERT_RESULT = text(
    "INSERT INTO cii.calculation_result (calc_id, calc_key, metric_id, formula_version, "
    "definition_hash, engine_version, issuer_id, period_basis, period_label, period_start, "
    "period_end, selection_policy, value, unit, status, warnings, trace, created_at) "
    "VALUES (:calc_id, :calc_key, :metric_id, :formula_version, :definition_hash, "
    ":engine_version, :issuer_id, :period_basis, :period_label, :period_start, :period_end, "
    ":selection_policy, :value, :unit, :status, CAST(:warnings AS jsonb), CAST(:trace AS jsonb), "
    ":created_at) "
    "ON CONFLICT (calc_key) DO NOTHING RETURNING calc_id"
)
_INSERT_INPUT = text(
    "INSERT INTO cii.calculation_input (calc_id, role, fact_id, input_calc_id) "
    "VALUES (:calc_id, :role, :fact_id, :input_calc_id)"
)
_SELECT_BY_KEY = text(f"SELECT {_COLUMNS} FROM cii.calculation_result WHERE calc_key = :calc_key")
_SELECT_BY_ID = text(f"SELECT {_COLUMNS} FROM cii.calculation_result WHERE calc_id = :calc_id")
_SELECT_INPUTS = text(
    "SELECT role, fact_id, input_calc_id FROM cii.calculation_input WHERE calc_id = :calc_id "
    "ORDER BY role"
)


def _json(value: Any) -> str:
    # pydantic's JSON mode writes Decimal as a string, so no binary float reaches the column.
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _from_row(row: Any) -> CalculationResult:
    raw_trace = row.trace if isinstance(row.trace, dict) else json.loads(row.trace)
    warnings = row.warnings if isinstance(row.warnings, list) else json.loads(row.warnings)
    trace = CalculationTrace.model_validate(raw_trace)
    return CalculationResult(
        calc_id=row.calc_id,
        calc_key=row.calc_key,
        metric_id=row.metric_id,
        issuer_id=row.issuer_id,
        period_basis=PeriodBasis(row.period_basis),
        period_label=row.period_label,
        value=row.value,
        unit=row.unit,
        status=CalcStatus(row.status),
        warnings=[DataWarning.model_validate(item) for item in warnings],
        trace=trace,
        citations=[],
        # No column of its own: the reasons are stored inside the trace JSONB (contract 2.2.0).
        reasons=list(trace.reasons),
    )


class PostgresCalculationRepository:
    """``CalculationRepository`` on ``cii.calculation_result`` / ``cii.calculation_input``."""

    def __init__(self, database: TransactionalDatabase) -> None:
        self._database = database

    def insert_once(
        self, result: CalculationResult, inputs: Sequence[CalcInputLink]
    ) -> CalculationResult:
        _validate_links(result, inputs)
        trace = result.trace
        parameters = {
            "calc_id": result.calc_id,
            "calc_key": result.calc_key,
            "metric_id": result.metric_id,
            "formula_version": trace.formula_version,
            "definition_hash": trace.definition_hash,
            "engine_version": trace.engine_version,
            "issuer_id": result.issuer_id,
            "period_basis": result.period_basis.value,
            "period_label": result.period_label,
            "period_start": trace.period_start,
            "period_end": trace.period_end,
            "selection_policy": trace.selection_policy.value,
            "value": result.value,
            "unit": result.unit,
            "status": result.status.value,
            "warnings": _json([item.model_dump(mode="json") for item in result.warnings]),
            "trace": _json(trace.model_dump(mode="json")),
            "created_at": trace.computed_at,
        }
        with self._database.transaction() as connection:
            inserted = connection.execute(_INSERT_RESULT, parameters).first()
            if inserted is not None:
                for link in sorted(inputs, key=lambda item: item.role):
                    connection.execute(
                        _INSERT_INPUT,
                        {
                            "calc_id": inserted.calc_id,
                            "role": link.role,
                            "fact_id": link.fact_id,
                            "input_calc_id": link.input_calc_id,
                        },
                    )
            row = connection.execute(_SELECT_BY_KEY, {"calc_key": result.calc_key}).one()
        return _from_row(row)

    def get_by_key(self, calc_key: str) -> CalculationResult | None:
        with self._database.transaction() as connection:
            row = connection.execute(_SELECT_BY_KEY, {"calc_key": calc_key}).first()
        return _from_row(row) if row is not None else None

    def get(self, calc_id: UUID) -> CalculationResult | None:
        with self._database.transaction() as connection:
            row = connection.execute(_SELECT_BY_ID, {"calc_id": calc_id}).first()
        return _from_row(row) if row is not None else None

    def inputs(self, calc_id: UUID) -> list[CalcInputLink]:
        with self._database.transaction() as connection:
            rows = connection.execute(_SELECT_INPUTS, {"calc_id": calc_id}).all()
        return [
            CalcInputLink(role=row.role, fact_id=row.fact_id, input_calc_id=row.input_calc_id)
            for row in rows
        ]


__all__ = [
    "CalculationRepository",
    "InMemoryCalculationRepository",
    "PostgresCalculationRepository",
]
