"""The metric catalogue (H §11.1, §11.2; ``config/metric_catalogue.v1.0.yaml``).

``YamlMetricCatalogue`` loads one or more catalogue documents (the normative v1.0 catalogue and,
optionally, the supplementary reported-value metrics of ``supplementary_metrics.v1.yaml``),
validates every entry with ``MetricDefinition`` plus the cross-entry rules below, resolves the
per-metric defaults (``default_policy`` by basis and ``missing_data`` from the document's
``defaults``) and computes ``definition_hash`` exactly as H §11.1 states:

    sha256(canonical_json({id, formula_version, basis, definition, inputs, expression, companion,
                           output, constraints, resolved policy, resolved missing_data}))

with the resolved values under the keys ``policy`` and ``missing_data``. ``name``,
``not_equivalent_to`` and ``eval_cases`` are documentation and are not hashed; nor are the
fields H §11.1 does not list (``cross_checks``, ``warnings_on``, ``always_warn``,
``sign_convention``).

Validation (a failure raises ``ConfigurationError`` at construction): the document's
``engine_contract`` is the one this engine implements; metric ids are unique across documents;
every expression operand is an input role and every non-rule input role is used; rule names are
implemented (``cii.finance.rules``) and receive exactly their roles; period expressions are known
and fit the metric's basis; metric inputs exist, share the basis and form no cycle; constraint
names are known; cross-check groups have a cross-check expression; output display fits the unit;
concept groups exist, and instant groups are read with ``inst(...)`` periods only, when a
``ConceptGroups`` document is given.

The catalogue never computes and never reads facts.
"""

from __future__ import annotations

import builtins
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final

import yaml
from pydantic import ValidationError

from cii.config import ConfigurationError
from cii.contracts.calc import (
    ExpressionNode,
    MetricCatalogueSpec,
    MetricDefaults,
    MetricDefinition,
)
from cii.contracts.enums import (
    CalcStatus,
    ErrorCode,
    FactSelectionPolicy,
    PeriodBasis,
    PeriodType,
)
from cii.contracts.errors import CalculationError
from cii.contracts.facts import ConceptGroups
from cii.contracts.ids import canonical_json, sha256_hex
from cii.finance.models import ENGINE_CONTRACT
from cii.finance.periods import EXPRESSIONS_BY_BASIS, PERIOD_EXPRESSIONS, PRIOR_OF
from cii.finance.rules import CROSS_CHECK_EXPRESSIONS, RULES

REPOSITORY_ROOT: Final = Path(__file__).resolve().parents[2]
NORMATIVE_CATALOGUE: Final = REPOSITORY_ROOT / "config" / "metric_catalogue.v1.0.yaml"
SUPPLEMENTARY_CATALOGUE: Final = Path(__file__).resolve().parent / "supplementary_metrics.v1.yaml"
SUBSTITUTE_CATALOGUE: Final = Path(__file__).resolve().parent / "supplementary_substitute_metrics.v1.yaml"
CONCEPT_GROUPS_FILE: Final = REPOSITORY_ROOT / "config" / "concept_groups.v1.0.yaml"

KNOWN_CONSTRAINTS: Final = frozenset(
    {
        "denominator_positive",
        "same_tag_across_periods_preferred",
        "three_month_duration",
        "q4_not_supported",
    }
)
_RATIO_DISPLAYS: Final = frozenset({"percent", "ratio"})
_MONEY_DISPLAYS: Final = frozenset({"currency_millions", "currency"})

# H §11.1: catalogue-level defaults when a document does not state them.
_FALLBACK_POLICY: Final[dict[PeriodBasis, FactSelectionPolicy]] = {
    PeriodBasis.FY: FactSelectionPolicy.latest_annual_report_basis,
    PeriodBasis.Q: FactSelectionPolicy.latest_quarterly_report_basis,
    PeriodBasis.YTD: FactSelectionPolicy.latest_quarterly_report_basis,
    PeriodBasis.INSTANT: FactSelectionPolicy.latest_quarterly_report_basis,
}


def resolve_defaults(metric: MetricDefinition, defaults: MetricDefaults | None) -> MetricDefinition:
    """The metric with ``default_policy`` and ``missing_data`` filled in (H §11.1)."""
    if defaults is None:
        policy = _FALLBACK_POLICY[metric.basis]
        missing = CalcStatus.not_computable
    else:
        by_basis = {
            PeriodBasis.FY: defaults.fy_policy,
            PeriodBasis.Q: defaults.q_policy,
            PeriodBasis.YTD: defaults.q_policy,
            PeriodBasis.INSTANT: defaults.instant_policy,
        }
        policy = by_basis[metric.basis]
        missing = defaults.missing_data
    return metric.model_copy(
        update={
            "default_policy": metric.default_policy or policy,
            "missing_data": metric.missing_data or missing,
        }
    )


def definition_hash(metric: MetricDefinition) -> str:
    """H §11.1 ``definition_hash`` of a metric (defaults resolved first if absent)."""
    resolved = (
        resolve_defaults(metric, None)
        if (metric.default_policy is None or metric.missing_data is None)
        else metric
    )
    return sha256_hex(
        canonical_json(
            {
                "id": resolved.id,
                "formula_version": resolved.formula_version,
                "basis": resolved.basis,
                "definition": resolved.definition,
                "inputs": resolved.inputs,
                "expression": resolved.expression,
                "companion": resolved.companion,
                "output": resolved.output,
                "constraints": resolved.constraints,
                "policy": resolved.default_policy,
                "missing_data": resolved.missing_data,
            }
        )
    )


def unknown_metric(metric_id: str) -> CalculationError:
    return CalculationError(
        ErrorCode.CALC_UNKNOWN_METRIC,
        retryable=False,
        user_message="The requested metric is not in the metric catalogue.",
        details={"metric_id": metric_id[:100]},
    )


def load_concept_groups(path: Path = CONCEPT_GROUPS_FILE) -> ConceptGroups:
    """Read a concept-group document (used to validate catalogue group references)."""
    return ConceptGroups.model_validate(_read_yaml(path))


class YamlMetricCatalogue:
    """``MetricCatalogue`` over validated catalogue documents (H §11.1)."""

    def __init__(
        self,
        paths: Sequence[Path] | None = None,
        *,
        concept_groups: ConceptGroups | None = None,
    ) -> None:
        sources = list(paths) if paths is not None else [NORMATIVE_CATALOGUE]
        documents = [(str(path.name), _read_yaml(path)) for path in sources]
        self._init(documents, concept_groups)

    @classmethod
    def from_documents(
        cls,
        documents: Sequence[Mapping[str, Any]],
        *,
        concept_groups: ConceptGroups | None = None,
    ) -> YamlMetricCatalogue:
        """Build from already-parsed documents (tests and tooling)."""
        catalogue = cls.__new__(cls)
        catalogue._init(
            [(f"document[{index}]", dict(doc)) for index, doc in enumerate(documents)],
            concept_groups,
        )
        return catalogue

    @classmethod
    def default(cls, *, include_supplementary: bool = True) -> YamlMetricCatalogue:
        """The normative catalogue (plus the supplementary metrics) validated against the
        configured concept groups."""
        paths = [NORMATIVE_CATALOGUE] + (
            [SUPPLEMENTARY_CATALOGUE, SUBSTITUTE_CATALOGUE] if include_supplementary else []
        )
        return cls(paths, concept_groups=load_concept_groups())

    # --- MetricCatalogue ----------------------------------------------------------------------

    def get(self, metric_id: str) -> MetricDefinition:
        try:
            return self._metrics[metric_id]
        except KeyError:
            error = unknown_metric(metric_id)
        raise error

    def list(self) -> list[MetricDefinition]:
        return list(self._metrics.values())

    # --- additions ----------------------------------------------------------------------------

    def definition_hash(self, metric_id: str) -> str:
        self.get(metric_id)
        return self._hashes[metric_id]

    def catalogue_version(self, metric_id: str) -> str:
        """``version`` of the document that defines the metric."""
        self.get(metric_id)
        return self._versions[metric_id]

    def keyword_map(self) -> dict[str, builtins.list[str]]:
        return {key: list(value) for key, value in self._keywords.items()}

    # --- loading ------------------------------------------------------------------------------

    def _init(
        self, documents: Sequence[tuple[str, dict[str, Any]]], groups: ConceptGroups | None
    ) -> None:
        metrics: dict[str, MetricDefinition] = {}
        versions: dict[str, str] = {}
        keywords: dict[str, builtins.list[str]] = {}
        for source, raw in documents:
            error: ConfigurationError | None = None
            try:
                spec = MetricCatalogueSpec.model_validate(raw)
            except ValidationError as exc:
                error = ConfigurationError(
                    f"metric catalogue {source} is invalid: {exc.error_count()} validation error(s)"
                )
            if error is not None:
                raise error
            if spec.engine_contract != ENGINE_CONTRACT:
                raise ConfigurationError(
                    f"metric catalogue {source} needs engine contract {spec.engine_contract!r}; "
                    f"this engine implements {ENGINE_CONTRACT!r}"
                )
            for metric in spec.metrics:
                if metric.id in metrics:
                    raise ConfigurationError(f"metric id {metric.id!r} is defined twice")
                metrics[metric.id] = resolve_defaults(metric, spec.defaults)
                versions[metric.id] = spec.version
            for key, words in spec.keyword_map.items():
                keywords.setdefault(key, []).extend(words)
        unknown_keys = sorted(set(keywords) - set(metrics))
        if unknown_keys:
            raise ConfigurationError(f"keyword_map names unknown metrics: {unknown_keys}")
        for metric in metrics.values():
            _validate_metric(metric, metrics, groups)
        _reject_cycles(metrics)
        self._metrics = metrics
        self._versions = versions
        self._keywords = keywords
        self._hashes = {metric_id: definition_hash(m) for metric_id, m in metrics.items()}


def _read_yaml(path: Path) -> dict[str, Any]:
    try:
        with path.open(encoding="utf-8") as handle:
            loaded = yaml.safe_load(handle)
    except (OSError, yaml.YAMLError):
        error = ConfigurationError(f"cannot read YAML document {path.name}")
    else:
        if isinstance(loaded, dict):
            return loaded
        error = ConfigurationError(f"YAML document {path.name} is not a mapping")
    raise error


def _expression_roles(node: ExpressionNode) -> list[str]:
    roles: list[str] = []
    for arg in node.args:
        if isinstance(arg, str):
            roles.append(arg)
        else:
            roles.extend(_expression_roles(arg))
    return roles


def _rule_names(node: ExpressionNode) -> list[str]:
    names = [node.name] if node.op == "rule" and node.name is not None else []
    for arg in node.args:
        if isinstance(arg, ExpressionNode):
            names.extend(_rule_names(arg))
    return names


def _validate_metric(
    metric: MetricDefinition,
    metrics: Mapping[str, MetricDefinition],
    groups: ConceptGroups | None,
) -> None:
    where = f"metric {metric.id!r}"
    roles = {item.role for item in metric.inputs}
    used = _expression_roles(metric.expression)
    unknown = sorted(set(used) - roles)
    if unknown:
        raise ConfigurationError(f"{where}: expression uses unknown roles {unknown}")
    rules = _rule_names(metric.expression)
    for name in rules:
        rule = RULES.get(name)
        if rule is None:
            raise ConfigurationError(f"{where}: rule {name!r} is not implemented")
        if rule.roles != roles:
            raise ConfigurationError(f"{where}: rule {name!r} needs roles {sorted(rule.roles)}")
    if rules and metric.expression.op != "rule":
        raise ConfigurationError(f"{where}: a rule must be the whole expression")
    if not rules:
        unused = sorted(roles - set(used))
        if unused:
            raise ConfigurationError(f"{where}: input roles {unused} are never used")
    allowed = EXPRESSIONS_BY_BASIS.get(metric.basis, frozenset())
    for item in metric.inputs:
        if item.period not in PERIOD_EXPRESSIONS or item.period not in allowed:
            raise ConfigurationError(
                f"{where}: period {item.period!r} is not allowed for basis {metric.basis.value}"
            )
        if item.metric is not None:
            referenced = metrics.get(item.metric)
            if referenced is None:
                raise ConfigurationError(f"{where}: input metric {item.metric!r} is unknown")
            if referenced.basis is not metric.basis:
                raise ConfigurationError(f"{where}: input metric {item.metric!r} has another basis")
        elif groups is not None:
            group = groups.groups.get(item.group or "")
            if group is None:
                raise ConfigurationError(f"{where}: concept group {item.group!r} is unknown")
            if (group.period_type is PeriodType.instant) != item.period.startswith("inst("):
                raise ConfigurationError(
                    f"{where}: period {item.period!r} does not fit the {group.period_type.value} "
                    f"group {item.group!r}"
                )
    unknown_constraints = sorted(set(metric.constraints) - KNOWN_CONSTRAINTS)
    if unknown_constraints:
        raise ConfigurationError(f"{where}: unknown constraints {unknown_constraints}")
    for check in metric.cross_checks:
        expression = CROSS_CHECK_EXPRESSIONS.get(check.group)
        if expression is None:
            raise ConfigurationError(f"{where}: no cross-check is implemented for {check.group!r}")
        missing = sorted(set(_expression_roles(expression)) - roles)
        if missing:
            raise ConfigurationError(f"{where}: cross-check {check.group!r} needs roles {missing}")
        if groups is not None and check.group not in groups.groups:
            raise ConfigurationError(f"{where}: concept group {check.group!r} is unknown")
    if metric.companion is not None:
        if metric.companion.change_unit != "percentage_points":
            raise ConfigurationError(f"{where}: companion change unit must be percentage_points")
        for item in metric.inputs:
            if (
                item.metric is not None
                or PRIOR_OF.get(item.period) != metric.companion.prior_period
            ):
                raise ConfigurationError(
                    f"{where}: companion {metric.companion.prior_period!r} does not shift every "
                    "input"
                )
    display = metric.output.display
    if metric.output.unit == "ratio" and display not in _RATIO_DISPLAYS:
        raise ConfigurationError(f"{where}: a ratio is displayed as percent or ratio")
    if metric.output.unit == "USD" and display not in _MONEY_DISPLAYS:
        raise ConfigurationError(f"{where}: a USD amount is displayed as currency")
    if metric.output.unit not in ("ratio", "USD"):
        raise ConfigurationError(f"{where}: output unit must be ratio or USD (no FX, D-36)")


def _reject_cycles(metrics: Mapping[str, MetricDefinition]) -> None:
    visiting: set[str] = set()
    done: set[str] = set()

    def visit(metric_id: str) -> None:
        if metric_id in done:
            return
        if metric_id in visiting:
            raise ConfigurationError(f"metric inputs form a cycle through {metric_id!r}")
        visiting.add(metric_id)
        for item in metrics[metric_id].inputs:
            if item.metric is not None:
                visit(item.metric)
        visiting.discard(metric_id)
        done.add(metric_id)

    for metric_id in metrics:
        visit(metric_id)


__all__ = [
    "CONCEPT_GROUPS_FILE",
    "KNOWN_CONSTRAINTS",
    "NORMATIVE_CATALOGUE",
    "SUBSTITUTE_CATALOGUE",
    "SUPPLEMENTARY_CATALOGUE",
    "YamlMetricCatalogue",
    "definition_hash",
    "load_concept_groups",
    "resolve_defaults",
    "unknown_metric",
]
