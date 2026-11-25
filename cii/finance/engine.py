"""The deterministic calculation engine (H §10.6, §11.3-§11.6; F §2.6, §4.5, §5).

``DeterministicCalculationEngine.calculate``:

1. looks the metric up in the catalogue (unknown -> ``CALC_UNKNOWN_METRIC``) and resolves the
   selection policy (request, else the metric's resolved default);
2. resolves the anchor period for the metric's basis and every input's period expression
   (``BasisAwarePeriodResolver``); all inputs use the anchor's basis filing, so prior-year
   comparatives come from the SAME basis filing (H §10.6 note);
3. selects one fact per concept-group input through ``FactSelector``, or evaluates a referenced
   metric (e.g. ``total_debt_v1``) recursively with the same period, policy and params;
4. checks every input: present (else ``CALC_MISSING_INPUT`` per role -- never zero), not
   conflicted (``FACTS_CONFLICT`` -> ``conflict``), in the concept group's unit (else
   ``CALC_UNIT_MISMATCH``, no FX), aligned with the requested period and with the other inputs of
   the same period within the H §10.6 tolerance (else ``CALC_PERIOD_MISMATCH``);
5. evaluates the expression tree with ``Decimal`` in a fresh precision-34 context, recording
   every operation as a ``CalcStep`` (operands are input roles, ``#n`` = the result of step n,
   or a constant's literal); ``denominator_positive`` turns a zero denominator into
   ``not_meaningful`` + ``CALC_DIVISION_BY_ZERO`` and a negative one into ``not_meaningful`` +
   ``NEGATIVE_DENOMINATOR``; a zero denominator is ``not_meaningful`` for every metric;
6. adds warnings: ``CONCEPT_VARIANT_USED``, ``RECAST_VALUES`` (both values in the details),
   ``TAG_SWITCH`` (``same_tag_across_periods_preferred``), ``cross_checks`` (e.g.
   ``GROSS_PROFIT_MISMATCH`` beyond 0.5 %), the rule's warnings (``DEBT_COMPONENTS_PARTIAL``)
   and ``always_warn`` (``CALCULATED_NOT_ADJUSTED``, attached to every result of the metric);
7. records the companion (prior-period value and change in percentage points) in the trace;
8. keeps ``value`` unrounded and writes the ``ROUND_HALF_UP`` display string to
   ``trace.display_value`` only;
9. computes ``calc_key`` (conventions §2.2) and persists insert-once by ``calc_key``; the stored
   row is returned, so repeated calls return the same ``calc_id``; ``citations`` are the
   ``FilingRef`` values of every input fact's filing.

Reasons for a non-``ok`` status are ``DataWarning`` values whose ``details["reason_code"]`` is the
H §11.3 ``ErrorCode`` (contract candidate ``CalcReason``, see ``cii.finance.models``).

``calc_key`` deviation (reported): when NO input of a calculation is bound to a fact or to another
calculation, the conventions §2.2 key would be identical for every issuer and period (all input
references are ``None``), and insert-once would hand one issuer's row to another. Only in that
case the engine adds ``cii.scope.*`` entries (issuer, basis, period dates) to the ``params`` it
hashes; request params may not use that prefix.

Not done here: SQL (``repo.py``), period rules (``periods.py``), named rules (``rules.py``), model
calls, binary floats, currency conversion.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, localcontext
from typing import Final, Literal, cast
from uuid import UUID, uuid4

from cii.contracts.calc import (
    CalcInput,
    CalcStep,
    CalculationRequest,
    CalculationResult,
    CalculationTrace,
    ComparisonRequest,
    ComparisonResult,
    ExpressionNode,
    MetricDefinition,
)
from cii.contracts.data_warning import DataWarning
from cii.contracts.enums import (
    CalcStatus,
    ErrorCode,
    FactSelectionPolicy,
    FactStatus,
    PeriodBasis,
    PeriodType,
    WarningCode,
)
from cii.contracts.errors import CalculationError, CIIError
from cii.contracts.facts import (
    ConceptGroup,
    ConceptGroups,
    FactQuery,
    FactSelection,
    FactSelectionRequest,
    FinancialFact,
    PeriodSpec,
    ResolvedPeriod,
)
from cii.contracts.filing import Filing, FilingRef
from cii.contracts.ids import calc_key as compute_calc_key
from cii.contracts.issuer import IssuerRef
from cii.contracts.warning_texts import warning
from cii.finance.api import MetricCatalogue
from cii.finance.catalogue import definition_hash, resolve_defaults
from cii.finance.models import (
    ENGINE_VERSION,
    REASON_CODE_KEY,
    REASON_WARNING_CODE,
    ROLE_KEY,
    CalcInputLink,
    reasons_of,
)
from cii.finance.periods import (
    PERIOD_TOLERANCE_DAYS,
    PRIOR_OF,
    BasisAwarePeriodResolver,
    duration_window,
    parse_quarter_label,
)
from cii.finance.repo import CalculationRepository
from cii.finance.rounding import arithmetic_context, display_value, rounding_rule
from cii.finance.rules import CROSS_CHECK_EXPRESSIONS, RULES
from cii.platform.clock import Clock
from cii.registry.api import FilingRegistry
from cii.xbrl.api import FactSelector, FactService

SCOPE_PARAM_PREFIX: Final = "cii.scope."
NON_ALIGNED_DAYS: Final = 31  # H §11.5
MAX_METRIC_DEPTH: Final = 4
_VALUE_STATUSES: Final = (CalcStatus.ok, CalcStatus.ok_with_warnings)
_BLOCKING_ORDER: Final = (CalcStatus.conflict, CalcStatus.not_computable, CalcStatus.not_meaningful)
_HUNDRED: Final = Decimal(100)

# Messages for reasons that have no WarningCode of their own (contract candidates, models.py).
_REASON_MESSAGES: Final[dict[ErrorCode, str]] = {
    ErrorCode.CALC_PERIOD_MISMATCH: (
        "Reported values for this input do not match the requested period; nothing is computed."
    ),
    ErrorCode.FACTS_CONFLICT: (
        "The issuer reported conflicting values for this input; no value is shown."
    ),
    ErrorCode.CALC_DIVISION_BY_ZERO: (
        "The ratio is not meaningful because the denominator is zero."
    ),
}


class _NotMeaningful(Exception):
    """Internal: evaluation stopped at a division (never leaves this module)."""

    def __init__(self, code: ErrorCode, roles: list[str]) -> None:
        super().__init__(code.value)
        self.code = code
        self.roles = roles


@dataclass
class _Call:
    """State of one ``calculate`` call (shared by nested metric evaluations)."""

    issuer_id: UUID
    spec: PeriodSpec
    policy: FactSelectionPolicy
    params: dict[str, str]
    filings: dict[str, Filing | None] = field(default_factory=dict)


@dataclass
class _Build:
    """What one metric evaluation accumulates for its trace and result."""

    inputs: list[CalcInput] = field(default_factory=list)
    steps: list[CalcStep] = field(default_factory=list)
    warnings: list[DataWarning] = field(default_factory=list)
    blocking: list[tuple[CalcStatus, DataWarning]] = field(default_factory=list)
    links: list[CalcInputLink] = field(default_factory=list)
    refs: list[tuple[str, UUID | str | None]] = field(default_factory=list)
    values: dict[str, Decimal] = field(default_factory=dict)
    facts: dict[str, FinancialFact] = field(default_factory=dict)

    def step(self, step: CalcStep) -> str:
        self.steps.append(step)
        return f"#{len(self.steps)}"


class DeterministicCalculationEngine:
    """``CalculationEngine`` (F §2.6): deterministic ``Decimal`` metrics with full provenance."""

    def __init__(
        self,
        *,
        catalogue: MetricCatalogue,
        resolver: BasisAwarePeriodResolver,
        selector: FactSelector,
        facts: FactService,
        registry: FilingRegistry,
        repository: CalculationRepository,
        clock: Clock,
        id_factory: Callable[[], UUID] = uuid4,
    ) -> None:
        self._catalogue = catalogue
        self._resolver = resolver
        self._selector = selector
        self._facts = facts
        self._registry = registry
        self._repository = repository
        self._clock = clock
        self._new_id = id_factory
        self._groups: ConceptGroups | None = None

    # --- CalculationEngine --------------------------------------------------------------------

    def calculate(self, req: CalculationRequest) -> CalculationResult:
        metric = self._metric(req.metric_id)
        reserved = sorted(key for key in req.params if key.startswith(SCOPE_PARAM_PREFIX))
        if reserved:
            raise CalculationError(
                ErrorCode.CALC_NOT_MEANINGFUL,
                retryable=False,
                user_message="Calculation parameters use a reserved name.",
                details={"reason": "reserved_param", "count": len(reserved)},
            )
        assert metric.default_policy is not None
        call = _Call(
            issuer_id=req.issuer_id,
            spec=req.period,
            policy=req.selection_policy or metric.default_policy,
            params=dict(req.params),
        )
        return self._run(metric, call, depth=0)

    def compare(self, req: ComparisonRequest) -> ComparisonResult:
        """H §11.5: the same metric per issuer with the same period spec; never filled in."""
        metrics = [self._metric(metric_id) for metric_id in req.metric_ids]
        notes: list[str] = []
        non_comparability: list[DataWarning] = []
        spec = req.period
        if req.alignment == "same_fiscal_year_label":
            spec, note = self._aligned_spec(req.issuer_ids, req.period)
            if note is not None:
                notes.append(note)
        else:
            notes.append("Each issuer uses its own latest period for the requested period kind.")
        cells: list[CalculationResult] = []
        for metric in metrics:
            metric_cells: list[CalculationResult] = []
            for issuer_id in req.issuer_ids:
                try:
                    cell = self.calculate(
                        CalculationRequest(metric_id=metric.id, issuer_id=issuer_id, period=spec)
                    )
                except CalculationError as exc:
                    if exc.code is ErrorCode.CALC_UNKNOWN_METRIC:
                        raise
                    reason = exc.details.get("reason")
                    notes.append(
                        f"{metric.id}: issuer {issuer_id}: no result for this period "
                        f"({exc.code.value}{', ' + str(reason) if reason else ''})."
                    )
                    non_comparability.append(
                        DataWarning(
                            code=WarningCode.FACTS_MISSING,
                            message=exc.user_message,
                            issuer_id=issuer_id,
                            details={
                                "metric_id": metric.id,
                                REASON_CODE_KEY: exc.code.value,
                                "reason": str(reason) if reason is not None else None,
                            },
                        )
                    )
                    continue
                metric_cells.append(cell)
                if cell.status not in _VALUE_STATUSES:
                    codes = ", ".join(sorted({r.code.value for r in reasons_of(cell)})) or "none"
                    notes.append(
                        f"{metric.id}: issuer {issuer_id} is {cell.status.value} "
                        f"(reasons: {codes}); shown as such, not filled in."
                    )
            cells.extend(metric_cells)
            non_comparability.extend(_fiscal_alignment(metric, metric_cells))
            non_comparability.extend(_tag_differences(metric, metric_cells))
        return ComparisonResult(
            cells=cells, alignment_notes=notes, non_comparability=_dedupe(non_comparability)
        )

    # --- evaluation ---------------------------------------------------------------------------

    def _metric(self, metric_id: str) -> MetricDefinition:
        metric = self._catalogue.get(metric_id)
        if metric.default_policy is None or metric.missing_data is None:
            metric = resolve_defaults(metric, None)
        return metric

    def _concept_groups(self) -> ConceptGroups:
        if self._groups is None:
            self._groups = self._facts.concept_groups()
        return self._groups

    def _run(self, metric: MetricDefinition, call: _Call, *, depth: int) -> CalculationResult:
        if depth > MAX_METRIC_DEPTH:
            raise CalculationError(
                ErrorCode.CALC_NOT_MEANINGFUL,
                retryable=False,
                user_message="The metric definition nests other metrics too deeply.",
                details={"metric_id": metric.id},
            )
        anchor = self._resolver.resolve_for_basis(call.issuer_id, call.spec, metric.basis)
        build = _Build()
        periods: dict[str, ResolvedPeriod] = {}
        missing_status = metric.missing_data or CalcStatus.not_computable
        for item in metric.inputs:
            period = self._resolver.relative(call.issuer_id, anchor, item.period)
            periods[item.role] = period
            if item.metric is not None:
                self._bind_metric(item.role, self._metric(item.metric), call, build, depth)
                continue
            assert item.group is not None
            fact = self._bind_group(
                build,
                call,
                role=item.role,
                group_name=item.group,
                period=period,
                optional=item.optional,
                missing_status=missing_status,
            )
            build.refs.append((item.role, fact.fact_id if fact is not None else None))
            if fact is not None:
                build.links.append(CalcInputLink(role=item.role, fact_id=fact.fact_id))
        self._check_alignment(metric, build, call)
        if "same_tag_across_periods_preferred" in metric.constraints:
            self._check_tag_switch(metric, build, call)

        value: Decimal | None = None
        root: str | None = None
        if not build.blocking:
            value, root = self._evaluate(metric, build, call, missing_status)
        if value is not None and root is not None:
            self._cross_checks(metric, build, call, periods)
            if metric.companion is not None:
                self._companion(metric, build, call, anchor, root, value)
        for code in metric.always_warn:
            build.warnings.append(warning(code, issuer_id=call.issuer_id, metric_id=metric.id))

        status = _status(build, value)
        if status not in _VALUE_STATUSES:
            value = None
        warnings = _dedupe([w for _, w in build.blocking] + build.warnings)
        return self._persist(metric, call, anchor, build, status, value, warnings)

    def _bind_metric(
        self, role: str, inner_metric: MetricDefinition, call: _Call, build: _Build, depth: int
    ) -> None:
        inner = self._run(inner_metric, call, depth=depth + 1)
        offset = len(build.steps)
        prefix = f"{role}."
        for bound in inner.trace.inputs:
            build.inputs.append(bound.model_copy(update={"role": prefix + bound.role}))
        for inner_step in inner.trace.steps:
            build.steps.append(
                inner_step.model_copy(
                    update={
                        "operands": [_shift_operand(o, prefix, offset) for o in inner_step.operands]
                    }
                )
            )
        build.inputs.append(
            CalcInput(
                role=role,
                concept_group=None,
                fact=None,
                input_metric_id=inner.metric_id,
                input_calc_key=inner.calc_key,
                candidates_considered=sum(1 for b in inner.trace.inputs if b.fact is not None),
                selection_reason=f"metric_output:{inner.status.value}",
                sec_filing_url=None,
            )
        )
        build.refs.append((role, inner.calc_key))
        build.links.append(CalcInputLink(role=role, input_calc_id=inner.calc_id))
        valued = inner.status in _VALUE_STATUSES and inner.value is not None
        for inner_warning in inner.warnings:
            # The inner metric's reasons travel only when it has no value (with prefixed roles).
            if valued and inner_warning.details.get(REASON_CODE_KEY) is not None:
                continue
            build.warnings.append(_prefixed(inner_warning, prefix))
        if valued:
            assert inner.value is not None
            build.values[role] = inner.value
            return
        code, status = {
            CalcStatus.conflict: (ErrorCode.FACTS_CONFLICT, CalcStatus.conflict),
            CalcStatus.not_meaningful: (ErrorCode.CALC_NOT_MEANINGFUL, CalcStatus.not_meaningful),
        }.get(inner.status, (ErrorCode.CALC_MISSING_INPUT, CalcStatus.not_computable))
        build.blocking.append(
            (status, _reason(code, call.issuer_id, role, input_metric_id=inner.metric_id))
        )

    def _bind_group(
        self,
        build: _Build,
        call: _Call,
        *,
        role: str,
        group_name: str,
        period: ResolvedPeriod,
        optional: bool,
        missing_status: CalcStatus,
    ) -> FinancialFact | None:
        """Select, check and record one concept-group input; return the usable fact or None."""
        group = self._concept_groups().groups.get(group_name)
        if group is None:
            raise CalculationError(
                ErrorCode.CALC_MISSING_INPUT,
                retryable=False,
                user_message="The metric definition references an unknown concept group.",
                details={"reason": "unknown_concept_group", "concept_group": group_name},
            )
        selection = self._selector.select(
            FactSelectionRequest(
                issuer_id=call.issuer_id,
                concept_group=group_name,
                period=period,
                policy=call.policy,
                basis_accession=period.basis_accession,
            )
        )
        fact = selection.selected
        if fact is not None and fact.issuer_id != call.issuer_id:
            raise CalculationError(
                ErrorCode.FACTS_CONFLICT,
                retryable=False,
                user_message="A selected fact belongs to another issuer.",
                details={"reason": "foreign_fact", "role": role},
            )
        build.inputs.append(
            CalcInput(
                role=role,
                concept_group=group_name,
                fact=fact,
                candidates_considered=len(selection.candidates),
                selection_reason=selection.reason,
                sec_filing_url=self._filing_url(fact, call) if fact is not None else None,
            )
        )
        if selection.reason == "conflict" or (
            fact is None and self._has_conflicted_facts(call, group, period)
        ):
            build.blocking.append(
                (
                    CalcStatus.conflict,
                    _reason(
                        ErrorCode.FACTS_CONFLICT, call.issuer_id, role, concept_group=group_name
                    ),
                )
            )
            return None
        if fact is None:
            other_unit = self._other_unit(call, group, period)
            if other_unit is not None:
                build.blocking.append(
                    (
                        CalcStatus.not_computable,
                        _reason(
                            ErrorCode.CALC_UNIT_MISMATCH,
                            call.issuer_id,
                            role,
                            concept_group=group_name,
                            unit=other_unit,
                        ),
                    )
                )
            elif not optional:
                build.blocking.append(
                    (
                        missing_status,
                        _reason(
                            ErrorCode.CALC_MISSING_INPUT,
                            call.issuer_id,
                            role,
                            concept_group=group_name,
                        ),
                    )
                )
            return None
        if fact.unit != group.unit:
            build.blocking.append(
                (
                    CalcStatus.not_computable,
                    _reason(
                        ErrorCode.CALC_UNIT_MISMATCH,
                        call.issuer_id,
                        role,
                        concept_group=group_name,
                        unit=fact.unit,
                    ),
                )
            )
            return None
        if not _period_matches(fact, period, group):
            build.blocking.append(
                (
                    CalcStatus.not_computable,
                    _reason(
                        ErrorCode.CALC_PERIOD_MISMATCH,
                        call.issuer_id,
                        role,
                        concept_group=group_name,
                        fact_period=_fact_period(fact),
                        requested_period=_requested_period(period),
                    ),
                )
            )
            return None
        self._selection_warnings(build, call, role, group_name, group, selection, fact)
        build.values[role] = fact.value_numeric
        build.facts[role] = fact
        return fact

    def _selection_warnings(
        self,
        build: _Build,
        call: _Call,
        role: str,
        group_name: str,
        group: ConceptGroup,
        selection: FactSelection,
        fact: FinancialFact,
    ) -> None:
        produced: set[WarningCode] = set()
        if fact.tag in group.variants:
            build.warnings.append(
                warning(
                    WarningCode.CONCEPT_VARIANT_USED,
                    issuer_id=call.issuer_id,
                    tag=f"{fact.taxonomy}:{fact.tag}",
                    role=role,
                    concept_group=group_name,
                )
            )
            produced.add(WarningCode.CONCEPT_VARIANT_USED)
        recast = sorted(
            (
                other
                for other in selection.candidates
                if other.tag == fact.tag
                and other.period_start == fact.period_start
                and other.period_end == fact.period_end
                and other.accession_number != fact.accession_number
                and other.value_numeric != fact.value_numeric
            ),
            key=lambda other: (other.filed_date, other.accession_number),
            reverse=True,
        )
        if recast:
            other = recast[0]
            build.warnings.append(
                warning(
                    WarningCode.RECAST_VALUES,
                    issuer_id=call.issuer_id,
                    policy=call.policy.value,
                    role=role,
                    tag=f"{fact.taxonomy}:{fact.tag}",
                    selected_value=str(fact.value_numeric),
                    selected_accession=fact.accession_number,
                    other_value=str(other.value_numeric),
                    other_accession=other.accession_number,
                )
            )
            produced.add(WarningCode.RECAST_VALUES)
        for item in selection.warnings:
            if item.code in produced:
                continue
            build.warnings.append(
                item.model_copy(
                    update={
                        "issuer_id": item.issuer_id or call.issuer_id,
                        "details": {**item.details, ROLE_KEY: role},
                    }
                )
            )

    def _check_alignment(self, metric: MetricDefinition, build: _Build, call: _Call) -> None:
        """Inputs of the same period expression must describe the same period (H §11.3)."""
        by_expression: dict[str, list[tuple[str, FinancialFact]]] = {}
        for item in metric.inputs:
            fact = build.facts.get(item.role)
            if fact is not None:
                by_expression.setdefault(item.period, []).append((item.role, fact))
        for members in by_expression.values():
            first_role, first = members[0]
            for role, fact in members[1:]:
                if not _same_period(first, fact):
                    build.blocking.append(
                        (
                            CalcStatus.not_computable,
                            _reason(
                                ErrorCode.CALC_PERIOD_MISMATCH,
                                call.issuer_id,
                                role,
                                aligned_with=first_role,
                                fact_period=_fact_period(fact),
                                other_period=_fact_period(first),
                            ),
                        )
                    )

    def _check_tag_switch(self, metric: MetricDefinition, build: _Build, call: _Call) -> None:
        by_group: dict[str, list[tuple[str, FinancialFact]]] = {}
        for item in metric.inputs:
            fact = build.facts.get(item.role)
            if item.group is not None and fact is not None:
                by_group.setdefault(item.group, []).append((item.role, fact))
        for group_name, members in by_group.items():
            if len({fact.tag for _, fact in members}) > 1:
                build.warnings.append(
                    warning(
                        WarningCode.TAG_SWITCH,
                        issuer_id=call.issuer_id,
                        tag=" vs ".join(f"{role}: {fact.tag}" for role, fact in members),
                        concept_group=group_name,
                    )
                )

    def _evaluate(
        self, metric: MetricDefinition, build: _Build, call: _Call, missing_status: CalcStatus
    ) -> tuple[Decimal | None, str | None]:
        expression = metric.expression
        if expression.op == "rule":
            assert expression.name is not None
            rule = RULES[expression.name]
            values: dict[str, Decimal | None] = {
                item.role: build.values.get(item.role) for item in metric.inputs
            }
            with localcontext(arithmetic_context()):
                outcome = rule.apply(values)
            for step in outcome.steps:
                build.step(step)
            for code, details in outcome.warnings:
                build.warnings.append(warning(code, issuer_id=call.issuer_id, **details))
            for role in outcome.missing_roles:
                build.blocking.append(
                    (missing_status, _reason(ErrorCode.CALC_MISSING_INPUT, call.issuer_id, role))
                )
            if outcome.value is None:
                return None, None
            return outcome.value, f"#{len(build.steps)}"
        positive = "denominator_positive" in metric.constraints
        try:
            return _Evaluator(build, positive).run(expression, build.values, lambda r: r)
        except _NotMeaningful as stop:
            if stop.code is ErrorCode.CALC_DIVISION_BY_ZERO:
                reason = _reason(stop.code, call.issuer_id, None, denominator=",".join(stop.roles))
            else:
                reason = warning(
                    WarningCode.NEGATIVE_DENOMINATOR,
                    issuer_id=call.issuer_id,
                    **{REASON_CODE_KEY: ErrorCode.CALC_NOT_MEANINGFUL.value},
                    denominator=",".join(stop.roles),
                )
            build.blocking.append((CalcStatus.not_meaningful, reason))
            return None, None

    def _cross_checks(
        self,
        metric: MetricDefinition,
        build: _Build,
        call: _Call,
        periods: Mapping[str, ResolvedPeriod],
    ) -> None:
        for check in metric.cross_checks:
            expression = CROSS_CHECK_EXPRESSIONS[check.group]
            roles = _roles_of(expression)
            period = periods[roles[0]]
            scratch = _Build()
            role = f"cross_check.{check.group}"
            reported = self._bind_group(
                scratch,
                call,
                role=role,
                group_name=check.group,
                period=period,
                optional=True,
                missing_status=CalcStatus.not_computable,
            )
            build.inputs.extend(scratch.inputs)
            if reported is None or scratch.blocking:
                continue
            evaluator = _Evaluator(build, positive=False)
            computed, label = evaluator.run(expression, build.values, lambda r: r)
            assert computed is not None
            with localcontext(arithmetic_context()):
                difference = computed - reported.value_numeric
                diff_label = build.step(
                    CalcStep(op="sub", operands=[label, role], result=difference)
                )
                if reported.value_numeric.is_zero():
                    mismatch = not difference.is_zero()
                    ratio: Decimal | None = None
                else:
                    ratio = difference / reported.value_numeric  # the step records exactly this
                    build.step(CalcStep(op="div", operands=[diff_label, role], result=ratio))
                    mismatch = abs(ratio) > check.tolerance_ratio
            if mismatch:
                build.warnings.append(
                    warning(
                        check.warning,
                        issuer_id=call.issuer_id,
                        computed_value=str(computed),
                        reported_value=str(reported.value_numeric),
                        reported_tag=f"{reported.taxonomy}:{reported.tag}",
                        reported_accession=reported.accession_number,
                        difference_ratio=str(ratio) if ratio is not None else None,
                        tolerance_ratio=str(check.tolerance_ratio),
                    )
                )

    def _companion(
        self,
        metric: MetricDefinition,
        build: _Build,
        call: _Call,
        anchor: ResolvedPeriod,
        root: str,
        value: Decimal,
    ) -> None:
        """Prior-period value and change in percentage points, recorded in the trace only."""
        scratch = _Build()
        prior_values: dict[str, Decimal] = {}
        for item in metric.inputs:
            assert item.group is not None
            period = self._resolver.relative(call.issuer_id, anchor, PRIOR_OF[item.period])
            label = f"companion.{item.role}"
            fact = self._bind_group(
                scratch,
                call,
                role=label,
                group_name=item.group,
                period=period,
                optional=False,
                missing_status=CalcStatus.not_computable,
            )
            if fact is not None:
                prior_values[item.role] = fact.value_numeric
        build.inputs.extend(scratch.inputs)
        if scratch.blocking:
            return
        positive = "denominator_positive" in metric.constraints
        try:
            prior, prior_label = _Evaluator(build, positive).run(
                metric.expression, prior_values, lambda r: f"companion.{r}"
            )
        except _NotMeaningful:
            return
        assert prior is not None
        with localcontext(arithmetic_context()):
            change = value - prior
            change_label = build.step(
                CalcStep(op="sub", operands=[root, prior_label], result=change)
            )
            hundred = build.step(CalcStep(op="const", operands=["100"], result=_HUNDRED))
            build.step(
                CalcStep(op="mul", operands=[change_label, hundred], result=change * _HUNDRED)
            )

    # --- persistence and provenance ------------------------------------------------------------

    def _persist(
        self,
        metric: MetricDefinition,
        call: _Call,
        anchor: ResolvedPeriod,
        build: _Build,
        status: CalcStatus,
        value: Decimal | None,
        warnings: list[DataWarning],
    ) -> CalculationResult:
        params = dict(call.params)
        if all(ref is None for _, ref in build.refs):
            params.update(
                {
                    f"{SCOPE_PARAM_PREFIX}issuer_id": str(call.issuer_id),
                    f"{SCOPE_PARAM_PREFIX}basis": anchor.basis.value,
                    f"{SCOPE_PARAM_PREFIX}period_start": (
                        anchor.period_start.isoformat() if anchor.period_start else ""
                    ),
                    f"{SCOPE_PARAM_PREFIX}period_end": anchor.period_end.isoformat(),
                }
            )
        key = compute_calc_key(
            metric_id=metric.id,
            formula_version=metric.formula_version,
            engine_version=ENGINE_VERSION,
            selection_policy=call.policy.value,
            inputs=build.refs,
            params=params,
        )
        trace = CalculationTrace(
            metric_id=metric.id,
            formula_version=metric.formula_version,
            definition_hash=definition_hash(metric),
            engine_version=ENGINE_VERSION,
            period_label=anchor.period_label,
            period_start=anchor.period_start,
            period_end=anchor.period_end,
            selection_policy=call.policy,
            inputs=build.inputs,
            steps=build.steps,
            raw_value=value,
            rounding=rounding_rule(metric.output),
            display_value=display_value(value, metric.output) if value is not None else None,
            warnings=warnings,
            computed_at=self._clock.now(),
        )
        result = CalculationResult(
            calc_id=self._new_id(),
            calc_key=key,
            metric_id=metric.id,
            issuer_id=call.issuer_id,
            period_basis=metric.basis,
            period_label=anchor.period_label,
            value=value,
            unit=metric.output.unit,
            status=status,
            warnings=warnings,
            trace=trace,
            citations=[],
        )
        stored = self._repository.insert_once(result, build.links)
        return stored.model_copy(update={"citations": self._citations(stored, call)})

    def _filing(self, fact: FinancialFact, call: _Call) -> Filing | None:
        accession = fact.accession_number
        if accession not in call.filings:
            filing: Filing | None = None
            try:
                filing = self._registry.get_filing(fact.filing_id or accession)
            except CIIError as exc:
                if exc.retryable:
                    raise
            call.filings[accession] = filing
        return call.filings[accession]

    def _filing_url(self, fact: FinancialFact, call: _Call) -> str | None:
        filing = self._filing(fact, call)
        if filing is None:
            return None
        return filing.sec_filing_index_url or filing.sec_primary_document_url

    def _citations(self, result: CalculationResult, call: _Call) -> list[FilingRef]:
        refs: list[FilingRef] = []
        seen: set[str] = set()
        for item in result.trace.inputs:
            if item.fact is None or item.fact.accession_number in seen:
                continue
            seen.add(item.fact.accession_number)
            filing = self._filing(item.fact, call)
            if filing is not None:
                refs.append(_filing_ref(filing, result.issuer_id))
        return refs

    def _has_conflicted_facts(
        self, call: _Call, group: ConceptGroup, period: ResolvedPeriod
    ) -> bool:
        """Facts in the group's unit for the period that ``cii.xbrl`` marked conflicted
        (H §10.3: excluded from selection, so a selector reports them as missing)."""
        facts = self._group_facts(call, group, period, FactStatus.conflicted)
        return any(
            fact.unit == group.unit and _period_matches(fact, period, group) for fact in facts
        )

    def _other_unit(self, call: _Call, group: ConceptGroup, period: ResolvedPeriod) -> str | None:
        """A unit other than the group's in which the issuer reports this group for the period."""
        units = sorted(
            {
                fact.unit
                for fact in self._group_facts(call, group, period, FactStatus.active)
                if fact.unit != group.unit and _period_matches(fact, period, group)
            }
        )
        return units[0] if units else None

    def _group_facts(
        self, call: _Call, group: ConceptGroup, period: ResolvedPeriod, status: FactStatus
    ) -> list[FinancialFact]:
        tolerance = timedelta(days=PERIOD_TOLERANCE_DAYS)
        return self._facts.query(
            FactQuery(
                issuer_id=call.issuer_id,
                taxonomy=self._concept_groups().default_taxonomy,
                tags=[*group.precedence, *group.variants],
                period_type=group.period_type,
                period_end_from=period.period_end - tolerance,
                period_end_to=period.period_end + tolerance,
                status=status,
            )
        )

    # --- comparison alignment ---------------------------------------------------------------

    def _aligned_spec(
        self, issuer_ids: Sequence[UUID], spec: PeriodSpec
    ) -> tuple[PeriodSpec, str | None]:
        """``same_fiscal_year_label``: align "latest" specs on the latest label every issuer has."""
        if spec.kind == "latest_fy":
            years: dict[UUID, int] = {}
            for issuer_id in issuer_ids:
                try:
                    period = self._resolver.resolve_for_basis(issuer_id, spec, PeriodBasis.FY)
                except CalculationError:
                    continue
                years[issuer_id] = period.period_end.year
            if len(set(years.values())) <= 1:
                return spec, (
                    f"All issuers aligned on FY{next(iter(years.values()))}." if years else None
                )
            target = min(years.values())
            listing = ", ".join(f"{issuer} FY{year}" for issuer, year in years.items())
            return PeriodSpec(kind="fiscal_year", fiscal_year=target), (
                f"Aligned on FY{target}, the latest fiscal year reported by every issuer "
                f"(latest available: {listing})."
            )
        if spec.kind == "latest_quarter":
            labels: dict[UUID, tuple[int, int]] = {}
            for issuer_id in issuer_ids:
                try:
                    period = self._resolver.resolve_for_basis(issuer_id, spec, PeriodBasis.Q)
                except CalculationError:
                    continue
                parsed = parse_quarter_label(period.period_label)
                if parsed is None:
                    return (
                        spec,
                        "Quarter labels could not be aligned; each issuer's latest quarter.",
                    )
                labels[issuer_id] = parsed
            if len(set(labels.values())) <= 1:
                return spec, None
            year, quarter = min(labels.values())
            if quarter not in (1, 2, 3):
                return spec, "Quarter labels could not be aligned; each issuer's latest quarter."
            listing = ", ".join(f"{i} Q{q} FY{y}" for i, (y, q) in labels.items())
            return (
                PeriodSpec(
                    kind="fiscal_quarter",
                    fiscal_year=year,
                    fiscal_quarter=cast(Literal[1, 2, 3], quarter),
                ),
                (
                    f"Aligned on Q{quarter} FY{year}, the latest quarter reported by every issuer "
                    f"(latest available: {listing})."
                ),
            )
        return spec, None


class _Evaluator:
    """Evaluates an expression tree with ``Decimal`` and records each operation."""

    def __init__(self, build: _Build, positive: bool) -> None:
        self._build = build
        self._positive = positive

    def run(
        self,
        node: ExpressionNode,
        values: Mapping[str, Decimal],
        label: Callable[[str], str],
    ) -> tuple[Decimal, str]:
        with localcontext(arithmetic_context()):
            return self._eval(node, values, label)

    def _operand(
        self, arg: ExpressionNode | str, values: Mapping[str, Decimal], label: Callable[[str], str]
    ) -> tuple[Decimal, str]:
        if isinstance(arg, str):
            return values[arg], label(arg)
        return self._eval(arg, values, label)

    def _eval(
        self, node: ExpressionNode, values: Mapping[str, Decimal], label: Callable[[str], str]
    ) -> tuple[Decimal, str]:
        if node.op == "const":
            assert node.value is not None
            return node.value, self._build.step(
                CalcStep(op="const", operands=[str(node.value)], result=node.value)
            )
        operands = [self._operand(arg, values, label) for arg in node.args]
        numbers = [number for number, _ in operands]
        labels = [text for _, text in operands]
        result: Decimal | None
        if node.op == "identity":
            if len(numbers) != 1:
                raise ValueError("identity takes one operand")
            result = numbers[0]
        elif node.op == "neg":
            if len(numbers) != 1:
                raise ValueError("neg takes one operand")
            result = -numbers[0]
        elif node.op == "add":
            result = sum(numbers[1:], numbers[0])
        elif node.op == "sub":
            result = numbers[0]
            for number in numbers[1:]:
                result -= number
        elif node.op == "mul":
            result = numbers[0]
            for number in numbers[1:]:
                result *= number
        elif node.op == "avg":
            result = sum(numbers[1:], numbers[0]) / Decimal(len(numbers))
        elif node.op == "div":
            if len(numbers) != 2:
                raise ValueError("div takes two operands")
            denominator = numbers[1]
            if denominator.is_zero() or (self._positive and denominator < 0):
                self._build.step(CalcStep(op="div", operands=labels, result=None))
                code = (
                    ErrorCode.CALC_DIVISION_BY_ZERO
                    if denominator.is_zero()
                    else ErrorCode.CALC_NOT_MEANINGFUL
                )
                raise _NotMeaningful(code, _roles_of(node.args[1]))
            result = numbers[0] / denominator
        else:
            raise ValueError(f"operator {node.op!r} cannot be evaluated here")
        return result, self._build.step(CalcStep(op=node.op, operands=labels, result=result))


# --- pure helpers -------------------------------------------------------------------------------


def _roles_of(arg: ExpressionNode | str) -> list[str]:
    if isinstance(arg, str):
        return [arg]
    roles: list[str] = []
    for item in arg.args:
        roles.extend(_roles_of(item))
    return roles


def _shift_operand(operand: str, prefix: str, offset: int) -> str:
    """Re-address an embedded (nested-metric) step operand: ``#n`` moves by ``offset``, a
    constant literal stays, an input role gets the outer role as prefix."""
    if operand.startswith("#") and operand[1:].isdigit():
        return f"#{int(operand[1:]) + offset}"
    if _is_number(operand):
        return operand
    return prefix + operand


def _is_number(text: str) -> bool:
    try:
        Decimal(text)
    except ArithmeticError:
        return False
    return True


def _prefixed(item: DataWarning, prefix: str) -> DataWarning:
    role = item.details.get(ROLE_KEY)
    if not isinstance(role, str):
        return item
    return item.model_copy(update={"details": {**item.details, ROLE_KEY: prefix + role}})


def _reason(
    code: ErrorCode, issuer_id: UUID, role: str | None, **details: str | None
) -> DataWarning:
    """A ``DataWarning`` carrying an H §11.3 reason (``details["reason_code"]``)."""
    payload: dict[str, str | None] = {REASON_CODE_KEY: code.value, ROLE_KEY: role, **details}
    warning_code = REASON_WARNING_CODE[code]
    message = _REASON_MESSAGES.get(code)
    if message is None:
        return warning(warning_code, issuer_id=issuer_id, **payload)
    return DataWarning(code=warning_code, message=message, issuer_id=issuer_id, details=payload)


def _status(build: _Build, value: Decimal | None) -> CalcStatus:
    statuses = {status for status, _ in build.blocking}
    for status in _BLOCKING_ORDER:
        if status in statuses:
            return status
    if value is None:  # defensive: nothing blocked but nothing computed
        return CalcStatus.not_computable
    return CalcStatus.ok_with_warnings if build.warnings else CalcStatus.ok


def _dedupe(items: Sequence[DataWarning]) -> list[DataWarning]:
    seen: set[str] = set()
    unique: list[DataWarning] = []
    for item in items:
        key = item.model_dump_json()
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def _period_matches(fact: FinancialFact, period: ResolvedPeriod, group: ConceptGroup) -> bool:
    """H §10.6 ``period_matches`` re-checked by the engine (tolerance and duration window)."""
    tolerance = PERIOD_TOLERANCE_DAYS
    if abs((fact.period_end - period.period_end).days) > tolerance:
        return False
    if group.period_type is PeriodType.instant:
        return fact.period_type is PeriodType.instant
    if fact.period_type is not PeriodType.duration or fact.period_start is None:
        return False
    if period.basis not in (PeriodBasis.FY, PeriodBasis.Q):
        return False
    low, high = duration_window(period.basis)
    if fact.duration_days is None or not low <= fact.duration_days <= high:
        return False
    if period.period_start is not None:
        return abs((fact.period_start - period.period_start).days) <= tolerance
    return True


def _same_period(a: FinancialFact, b: FinancialFact) -> bool:
    tolerance = PERIOD_TOLERANCE_DAYS
    if a.period_type is not b.period_type or abs((a.period_end - b.period_end).days) > tolerance:
        return False
    if a.period_start is None or b.period_start is None:
        return a.period_start is None and b.period_start is None
    return abs((a.period_start - b.period_start).days) <= tolerance


def _fact_period(fact: FinancialFact) -> str:
    return _span(fact.period_start, fact.period_end)


def _requested_period(period: ResolvedPeriod) -> str:
    return _span(period.period_start, period.period_end)


def _span(start: date | None, end: date) -> str:
    return f"{start.isoformat()}..{end.isoformat()}" if start else end.isoformat()


def _filing_ref(filing: Filing, issuer_id: UUID) -> FilingRef:
    names = {filer.cik: filer.conformed_name for filer in filing.header_filers}
    joint = [
        IssuerRef(issuer_id=link.issuer_id, cik=link.cik, name=names[link.cik])
        for link in filing.linked_issuers
        if link.issuer_id != issuer_id and link.cik in names
    ]
    return FilingRef(
        filing_id=filing.filing_id,
        accession_number=filing.accession_number,
        form=filing.form,
        filing_date=filing.filing_date,
        report_date=filing.report_date,
        archive_cik=filing.archive_cik,
        sec_primary_document_url=filing.sec_primary_document_url,
        sec_filing_index_url=filing.sec_filing_index_url,
        joint_filers=joint,
    )


def _fiscal_alignment(
    metric: MetricDefinition, cells: Sequence[CalculationResult]
) -> list[DataWarning]:
    """H §11.5: period ends more than 31 days apart -> ``NON_ALIGNED_FISCAL_PERIODS``."""
    dated = [cell for cell in cells if cell.status in _VALUE_STATUSES]
    if len(dated) < 2:
        return []
    ends = [cell.trace.period_end for cell in dated]
    if (max(ends) - min(ends)).days <= NON_ALIGNED_DAYS:
        return []
    dates = "; ".join(
        f"{cell.period_label} {_span(cell.trace.period_start, cell.trace.period_end)}"
        for cell in dated
    )
    return [
        warning(
            WarningCode.NON_ALIGNED_FISCAL_PERIODS,
            dates=dates,
            metric_id=metric.id,
            issuers=",".join(str(cell.issuer_id) for cell in dated),
        )
    ]


def _tag_differences(
    metric: MetricDefinition, cells: Sequence[CalculationResult]
) -> list[DataWarning]:
    """H §11.5: different tags for the same concept group across issuers."""
    found: list[DataWarning] = []
    for item in metric.inputs:
        if item.group is None:
            continue
        tags: dict[UUID, str] = {}
        for cell in cells:
            for bound in cell.trace.inputs:
                if bound.role == item.role and bound.fact is not None:
                    tags[cell.issuer_id] = f"{bound.fact.taxonomy}:{bound.fact.tag}"
        if len(set(tags.values())) > 1:
            listing = "; ".join(f"{issuer}: {tag}" for issuer, tag in tags.items())
            found.append(
                DataWarning(
                    code=WarningCode.TAG_SWITCH,
                    message=(
                        f"Issuers report {item.group} with different XBRL elements; "
                        "see each calculation trace."
                    ),
                    details={
                        "metric_id": metric.id,
                        "role": item.role,
                        "concept_group": item.group,
                        "tags": listing,
                    },
                )
            )
    return found


__all__ = ["MAX_METRIC_DEPTH", "SCOPE_PARAM_PREFIX", "DeterministicCalculationEngine"]
