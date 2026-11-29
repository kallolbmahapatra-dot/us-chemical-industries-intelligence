"""Period resolution for calculations (H §10.5; conventions §4).

``FactBackedPeriodResolver`` turns a ``PeriodSpec`` into concrete dates and a basis filing using
only the filing registry (``report_date`` of the issuer's 10-K / 10-Q originals) and the facts of
the basis filing (period start dates, reported ``fy`` / ``fp``). It also resolves the relative
period expressions of the metric catalogue (``fy(t)``, ``fy(t-1)``, ``q(t)``, ``q(t-4)``,
``inst(fy_end t)``, ``inst(fy_end t-1)``, ``inst(latest)``) against a resolved anchor period.

Rules implemented:

* Fiscal-year label ``FY{YYYY}``: the calendar year of the fiscal period END date
  (conventions §4). Quarter label ``Q{n} FY{YYYY}`` from the ``fp`` / ``fy`` the issuer reported in
  the 10-Q for its own current period, so that a ``fiscal_quarter`` request (H §10.5: "10-Q whose
  facts carry fy = N, fp = Qq") round-trips to the same label.
* Basis filings are originals of form 10-K / 10-Q; a later amendment for the same ``report_date``
  becomes the basis if it carries facts (H §10.5). Transition reports (10-KT, 10-QT) are not
  fiscal years or quarters and are never a basis.
* INSTANT-basis metrics with a fiscal-year spec resolve to the balance sheet at that fiscal-year
  end in the basis 10-K; ``latest_instant`` is the later of the latest 10-Q and 10-K
  ``report_date``; ``as_of`` is the latest such date on or before the given date.
* Fourth quarters are not reported on 10-Q: a quarterly metric with a fiscal-year spec raises
  ``CALC_PERIOD_MISMATCH`` (``q4_not_supported``, H §10.5 / §11.2).

Not done here: fact selection (``cii.xbrl``), arithmetic, persistence. No date is invented: when
no fact reveals a duration's start date, ``period_start`` is the previous basis period's end plus
one day if the registry knows it, else ``None``.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Final, Protocol, runtime_checkable
from uuid import UUID

from cii.contracts.enums import ErrorCode, FormFamily, PeriodBasis, PeriodType
from cii.contracts.errors import CalculationError
from cii.contracts.facts import FactQuery, FinancialFact, PeriodSpec, ResolvedPeriod
from cii.contracts.filing import Filing, FilingQuery
from cii.finance.api import PeriodResolver
from cii.platform.request_cache import memo
from cii.registry.api import FilingRegistry
from cii.xbrl.api import FactService

# Conventions §4: annual and quarterly duration windows (inclusive day counts) and the H §10.6
# period-matching tolerance.
FY_DURATION_DAYS: Final = (335, 395)
Q_DURATION_DAYS: Final = (61, 121)
PERIOD_TOLERANCE_DAYS: Final = 10

FY_T: Final = "fy(t)"
FY_T_1: Final = "fy(t-1)"
Q_T: Final = "q(t)"
Q_T_4: Final = "q(t-4)"
INST_FY_END_T: Final = "inst(fy_end t)"
INST_FY_END_T_1: Final = "inst(fy_end t-1)"
INST_LATEST: Final = "inst(latest)"

PERIOD_EXPRESSIONS: Final = frozenset(
    {FY_T, FY_T_1, Q_T, Q_T_4, INST_FY_END_T, INST_FY_END_T_1, INST_LATEST}
)
# Expressions a metric of each basis may use (the anchor period has the metric's basis).
EXPRESSIONS_BY_BASIS: Final[dict[PeriodBasis, frozenset[str]]] = {
    PeriodBasis.FY: frozenset({FY_T, FY_T_1, INST_FY_END_T, INST_FY_END_T_1}),
    PeriodBasis.Q: frozenset({Q_T, Q_T_4}),
    PeriodBasis.INSTANT: frozenset({INST_LATEST}),
}
# The prior-period expression of each current-period expression (companion values, H §11.2).
PRIOR_OF: Final[dict[str, str]] = {FY_T: FY_T_1, Q_T: Q_T_4, INST_FY_END_T: INST_FY_END_T_1}

_ANNUAL_FORMS: Final = frozenset({"10-K", "10-K405"})
_QUARTERLY_FORMS: Final = frozenset({"10-Q"})
_QUARTER_LABEL = re.compile(r"^Q([1-4]) FY([0-9]{4})$")


@runtime_checkable
class BasisAwarePeriodResolver(PeriodResolver, Protocol):
    """``PeriodResolver`` plus what the engine needs (methods added by ``cii.finance``)."""

    def resolve_for_basis(
        self, issuer_id: UUID, spec: PeriodSpec, basis: PeriodBasis
    ) -> ResolvedPeriod: ...

    def relative(
        self, issuer_id: UUID, anchor: ResolvedPeriod, expression: str
    ) -> ResolvedPeriod: ...


def natural_basis(spec: PeriodSpec) -> PeriodBasis:
    """The basis a spec has on its own: fiscal years, quarters or balance-sheet dates."""
    if spec.kind in ("latest_fy", "fiscal_year"):
        return PeriodBasis.FY
    if spec.kind in ("latest_quarter", "fiscal_quarter"):
        return PeriodBasis.Q
    return PeriodBasis.INSTANT


def fy_label(period_end: date) -> str:
    """Conventions §4: ``FY{YYYY}`` with the calendar year of the fiscal period end date."""
    return f"FY{period_end.year:04d}"


def as_of_label(period_end: date) -> str:
    return f"as of {period_end.isoformat()}"


def parse_quarter_label(label: str) -> tuple[int, int] | None:
    """``(fiscal_year, quarter)`` of a ``Q{n} FY{YYYY}`` label, else ``None``."""
    match = _QUARTER_LABEL.fullmatch(label)
    return (int(match.group(2)), int(match.group(1))) if match else None


def duration_window(basis: PeriodBasis) -> tuple[int, int]:
    return Q_DURATION_DAYS if basis is PeriodBasis.Q else FY_DURATION_DAYS


def shift_years(value: date, years: int) -> date:
    """The same month and day ``years`` later; 29 February becomes 28 February."""
    try:
        return value.replace(year=value.year + years)
    except ValueError:
        return value.replace(year=value.year + years, day=28)


def period_unavailable(spec: PeriodSpec, reason: str) -> CalculationError:
    return CalculationError(
        ErrorCode.CALC_MISSING_INPUT,
        retryable=False,
        user_message="No periodic report of this issuer covers the requested period.",
        details={"reason": reason, "period_kind": spec.kind},
    )


def period_incompatible(spec: PeriodSpec, basis: PeriodBasis, reason: str) -> CalculationError:
    return CalculationError(
        ErrorCode.CALC_PERIOD_MISMATCH,
        retryable=False,
        user_message="The requested period does not match the period basis of this metric.",
        details={"reason": reason, "period_kind": spec.kind, "basis": basis.value},
    )


@dataclass(frozen=True, slots=True)
class _Basis:
    """A basis filing and the facts it carries (looked up once per resolution)."""

    filing: Filing
    report_date: date


class FactBackedPeriodResolver:
    """``PeriodResolver`` over the filing registry and the facts of the basis filing (H §10.5)."""

    def __init__(self, registry: FilingRegistry, facts: FactService) -> None:
        self._registry = registry
        self._facts = facts

    # --- PeriodResolver ---------------------------------------------------------------------

    def resolve(self, issuer_id: UUID, spec: PeriodSpec) -> ResolvedPeriod:
        return self.resolve_for_basis(issuer_id, spec, natural_basis(spec))

    # --- additions ----------------------------------------------------------------------------

    def resolve_for_basis(
        self, issuer_id: UUID, spec: PeriodSpec, basis: PeriodBasis
    ) -> ResolvedPeriod:
        """Resolve ``spec`` for a metric of ``basis`` (H §10.5 table and the INSTANT rule)."""
        return memo(
            ("period", issuer_id, spec.model_dump_json(), basis.value),
            lambda: self._resolve_for_basis(issuer_id, spec, basis),
        )

    def _resolve_for_basis(
        self, issuer_id: UUID, spec: PeriodSpec, basis: PeriodBasis
    ) -> ResolvedPeriod:
        kind = spec.kind
        if basis is PeriodBasis.FY:
            if kind in ("latest_quarter", "fiscal_quarter"):
                raise period_incompatible(spec, basis, "annual_metric_quarter_period")
            return self._fiscal_year(issuer_id, spec)
        if basis is PeriodBasis.Q:
            if kind in ("latest_fy", "fiscal_year"):
                raise period_incompatible(spec, basis, "q4_not_supported")
            return self._quarter(issuer_id, spec)
        if basis is PeriodBasis.INSTANT:
            if kind in ("latest_fy", "fiscal_year"):
                return _as_instant(self._fiscal_year(issuer_id, spec))
            if kind in ("latest_quarter", "fiscal_quarter"):
                return _as_instant(self._quarter(issuer_id, spec))
            return self._instant(issuer_id, spec)
        raise period_incompatible(spec, basis, "unsupported_basis")

    def relative(self, issuer_id: UUID, anchor: ResolvedPeriod, expression: str) -> ResolvedPeriod:
        """Resolve a catalogue period expression against the metric's anchor period."""
        if expression in (FY_T, Q_T):
            return anchor
        if expression in (INST_LATEST, INST_FY_END_T):
            return ResolvedPeriod(
                basis=PeriodBasis.INSTANT,
                period_label=anchor.period_label,
                period_start=None,
                period_end=anchor.period_end,
                basis_accession=anchor.basis_accession,
            )
        if expression == FY_T_1:
            return self._prior_fiscal_year(issuer_id, anchor)
        if expression == INST_FY_END_T_1:
            prior = self._prior_fiscal_year(issuer_id, anchor)
            return ResolvedPeriod(
                basis=PeriodBasis.INSTANT,
                period_label=prior.period_label,
                period_start=None,
                period_end=prior.period_end,
                basis_accession=anchor.basis_accession,
            )
        if expression == Q_T_4:
            return self._prior_year_quarter(issuer_id, anchor)
        raise CalculationError(
            ErrorCode.CALC_PERIOD_MISMATCH,
            retryable=False,
            user_message="The metric definition uses an unknown period expression.",
            details={"reason": "unknown_period_expression"},
        )

    # --- fiscal years -------------------------------------------------------------------------

    def _fiscal_year(self, issuer_id: UUID, spec: PeriodSpec) -> ResolvedPeriod:
        annuals = self._originals(issuer_id, FormFamily.form_10k, _ANNUAL_FORMS)
        chosen: Filing | None
        if spec.kind == "fiscal_year":
            if spec.fiscal_year is None:
                raise period_unavailable(spec, "fiscal_year_missing")
            in_year = [f for f in annuals if _report(f).year == spec.fiscal_year]
            chosen = in_year[-1] if in_year else None
        elif spec.kind == "as_of":
            if spec.as_of is None:
                raise period_unavailable(spec, "as_of_missing")
            as_of = spec.as_of
            eligible = [f for f in annuals if _report(f) <= as_of]
            chosen = eligible[-1] if eligible else None
        else:  # latest_fy, latest_instant
            chosen = annuals[-1] if annuals else None
        if chosen is None:
            raise period_unavailable(spec, "no_annual_report")
        basis = self._with_amendment(issuer_id, chosen, FormFamily.form_10k)
        end = basis.report_date
        start = self._duration_start(issuer_id, basis.filing, end, PeriodBasis.FY)
        if start is None:
            previous = [f for f in annuals if _report(f) < end]
            if previous and _in_window(
                _report(previous[-1]) + timedelta(days=1), end, PeriodBasis.FY
            ):
                start = _report(previous[-1]) + timedelta(days=1)
        return ResolvedPeriod(
            basis=PeriodBasis.FY,
            period_label=fy_label(end),
            period_start=start,
            period_end=end,
            basis_accession=basis.filing.accession_number,
        )

    def _prior_fiscal_year(self, issuer_id: UUID, anchor: ResolvedPeriod) -> ResolvedPeriod:
        if anchor.period_start is not None:
            end = anchor.period_start - timedelta(days=1)
        else:
            annuals = self._originals(issuer_id, FormFamily.form_10k, _ANNUAL_FORMS)
            earlier = [f for f in annuals if _report(f) < anchor.period_end - timedelta(days=300)]
            if not earlier:
                end = shift_years(anchor.period_end, -1)
            else:
                end = _report(earlier[-1])
        start = self._fact_start(issuer_id, anchor.basis_accession, end, PeriodBasis.FY)
        return ResolvedPeriod(
            basis=PeriodBasis.FY,
            period_label=fy_label(end),
            period_start=start,
            period_end=end,
            basis_accession=anchor.basis_accession,
        )

    # --- quarters -----------------------------------------------------------------------------

    def _quarter(self, issuer_id: UUID, spec: PeriodSpec) -> ResolvedPeriod:
        quarterlies = self._originals(issuer_id, FormFamily.form_10q, _QUARTERLY_FORMS)
        chosen: Filing | None = None
        label: str | None = None
        if spec.kind == "fiscal_quarter":
            if spec.fiscal_year is None or spec.fiscal_quarter is None:
                raise period_unavailable(spec, "fiscal_quarter_missing")
            wanted = (spec.fiscal_year, f"Q{spec.fiscal_quarter}")
            for filing in reversed(quarterlies):
                if self._reported_fy_fp(issuer_id, filing) == wanted:
                    chosen = filing
                    label = f"Q{spec.fiscal_quarter} FY{spec.fiscal_year:04d}"
                    break
        elif spec.kind == "as_of":
            if spec.as_of is None:
                raise period_unavailable(spec, "as_of_missing")
            as_of = spec.as_of
            eligible = [f for f in quarterlies if _report(f) <= as_of]
            chosen = eligible[-1] if eligible else None
        else:  # latest_quarter, latest_instant
            chosen = quarterlies[-1] if quarterlies else None
        if chosen is None:
            raise period_unavailable(spec, "no_quarterly_report")
        basis = self._with_amendment(issuer_id, chosen, FormFamily.form_10q)
        end = basis.report_date
        if label is None:
            label = self._quarter_label(issuer_id, basis.filing, end)
        start = self._duration_start(issuer_id, basis.filing, end, PeriodBasis.Q)
        return ResolvedPeriod(
            basis=PeriodBasis.Q,
            period_label=label,
            period_start=start,
            period_end=end,
            basis_accession=basis.filing.accession_number,
        )

    def _prior_year_quarter(self, issuer_id: UUID, anchor: ResolvedPeriod) -> ResolvedPeriod:
        target = shift_years(anchor.period_end, -1)
        candidates = self._basis_facts(
            issuer_id,
            anchor.basis_accession,
            target - timedelta(days=PERIOD_TOLERANCE_DAYS),
            target + timedelta(days=PERIOD_TOLERANCE_DAYS),
        )
        periods = Counter(
            (fact.period_start, fact.period_end)
            for fact in candidates
            if fact.period_start is not None and _in_window_days(fact.duration_days, PeriodBasis.Q)
        )
        start: date | None
        if periods:
            (start, end), _ = min(periods.items(), key=lambda item: (-item[1], str(item[0])))
        else:
            end = target
            start = shift_years(anchor.period_start, -1) if anchor.period_start else None
        parsed = parse_quarter_label(anchor.period_label)
        label = f"Q{parsed[1]} FY{parsed[0] - 1:04d}" if parsed else f"quarter ended {end}"
        return ResolvedPeriod(
            basis=PeriodBasis.Q,
            period_label=label,
            period_start=start,
            period_end=end,
            basis_accession=anchor.basis_accession,
        )

    def _quarter_label(self, issuer_id: UUID, filing: Filing, end: date) -> str:
        reported = self._reported_fy_fp(issuer_id, filing)
        if reported is not None and reported[1] in ("Q1", "Q2", "Q3", "Q4"):
            return f"{reported[1]} FY{reported[0]:04d}"
        return f"quarter ended {end.isoformat()}"

    def _reported_fy_fp(self, issuer_id: UUID, filing: Filing) -> tuple[int, str] | None:
        """The (fy, fp) the filing's facts report for its own current period (most common)."""
        if filing.report_date is None:
            return None
        facts = self._basis_facts(
            issuer_id, filing.accession_number, filing.report_date, filing.report_date
        )
        pairs = Counter(
            (fact.reported_fiscal_year, fact.reported_fiscal_period)
            for fact in facts
            if fact.reported_fiscal_year is not None and fact.reported_fiscal_period is not None
        )
        if not pairs:
            return None
        (fy, fp), _ = min(pairs.items(), key=lambda item: (-item[1], str(item[0])))
        assert fy is not None and fp is not None
        return fy, fp

    # --- instants -----------------------------------------------------------------------------

    def _instant(self, issuer_id: UUID, spec: PeriodSpec) -> ResolvedPeriod:
        annuals = self._originals(issuer_id, FormFamily.form_10k, _ANNUAL_FORMS)
        quarterlies = self._originals(issuer_id, FormFamily.form_10q, _QUARTERLY_FORMS)
        if spec.kind == "as_of":
            if spec.as_of is None:
                raise period_unavailable(spec, "as_of_missing")
            as_of = spec.as_of
            annuals = [f for f in annuals if _report(f) <= as_of]
            quarterlies = [f for f in quarterlies if _report(f) <= as_of]
        # The later balance-sheet date wins; on the same date the annual report is the basis.
        candidates = [(_report(f), 1, f) for f in annuals[-1:]]
        candidates += [(_report(f), 0, f) for f in quarterlies[-1:]]
        if not candidates:
            raise period_unavailable(spec, "no_periodic_report")
        _, rank, chosen = max(candidates, key=lambda item: (item[0], item[1]))
        family = FormFamily.form_10k if rank == 1 else FormFamily.form_10q
        basis = self._with_amendment(issuer_id, chosen, family)
        return ResolvedPeriod(
            basis=PeriodBasis.INSTANT,
            period_label=as_of_label(basis.report_date),
            period_start=None,
            period_end=basis.report_date,
            basis_accession=basis.filing.accession_number,
        )

    # --- registry and fact helpers -----------------------------------------------------------

    def _originals(
        self, issuer_id: UUID, family: FormFamily, forms: frozenset[str]
    ) -> list[Filing]:
        """Originals of the family with a report date, oldest report date first."""
        filings = self._registry.list_filings(
            FilingQuery(issuer_ids=[issuer_id], form_families=[family])
        )
        chosen = [
            f
            for f in filings
            if not f.is_amendment and f.form.strip() in forms and f.report_date is not None
        ]
        return sorted(chosen, key=lambda f: (_report(f), f.filing_date, f.accession_number))

    def _with_amendment(self, issuer_id: UUID, original: Filing, family: FormFamily) -> _Basis:
        """H §10.5: a later amendment for the same report date is the basis if it has facts."""
        report = _report(original)
        filings = self._registry.list_filings(
            FilingQuery(issuer_ids=[issuer_id], form_families=[family])
        )
        amendments = sorted(
            (
                f
                for f in filings
                if f.is_amendment
                and f.report_date == report
                and (f.filing_date, f.accession_number)
                > (original.filing_date, original.accession_number)
            ),
            key=lambda f: (f.filing_date, f.accession_number),
            reverse=True,
        )
        for amendment in amendments:
            if self._facts.query(
                FactQuery(issuer_id=issuer_id, accession_number=amendment.accession_number)
            ):
                return _Basis(filing=amendment, report_date=report)
        return _Basis(filing=original, report_date=report)

    def _basis_facts(
        self, issuer_id: UUID, accession: str | None, end_from: date, end_to: date
    ) -> list[FinancialFact]:
        if accession is None:
            return []
        return self._facts.query(
            FactQuery(
                issuer_id=issuer_id,
                accession_number=accession,
                period_end_from=end_from,
                period_end_to=end_to,
            )
        )

    def _duration_start(
        self, issuer_id: UUID, filing: Filing, end: date, basis: PeriodBasis
    ) -> date | None:
        return self._fact_start(issuer_id, filing.accession_number, end, basis)

    def _fact_start(
        self, issuer_id: UUID, accession: str | None, end: date, basis: PeriodBasis
    ) -> date | None:
        """Most common start of the basis filing's duration facts ending on ``end``."""
        facts = self._basis_facts(issuer_id, accession, end, end)
        return _most_common_start(
            f
            for f in facts
            if f.period_type is PeriodType.duration and _in_window_days(f.duration_days, basis)
        )


def _report(filing: Filing) -> date:
    assert filing.report_date is not None
    return filing.report_date


def _as_instant(period: ResolvedPeriod) -> ResolvedPeriod:
    return ResolvedPeriod(
        basis=PeriodBasis.INSTANT,
        period_label=period.period_label,
        period_start=None,
        period_end=period.period_end,
        basis_accession=period.basis_accession,
    )


def _in_window_days(days: int | None, basis: PeriodBasis) -> bool:
    low, high = duration_window(basis)
    return days is not None and low <= days <= high


def _in_window(start: date, end: date, basis: PeriodBasis) -> bool:
    return _in_window_days((end - start).days + 1, basis)


def _most_common_start(facts: Iterable[FinancialFact]) -> date | None:
    starts = Counter(f.period_start for f in facts if f.period_start is not None)
    if not starts:
        return None
    # Ties go to the earliest start: deterministic and independent of row order.
    return min(starts.items(), key=lambda item: (-item[1], item[0]))[0]


__all__ = [
    "EXPRESSIONS_BY_BASIS",
    "FY_DURATION_DAYS",
    "PERIOD_EXPRESSIONS",
    "PERIOD_TOLERANCE_DAYS",
    "PRIOR_OF",
    "Q_DURATION_DAYS",
    "BasisAwarePeriodResolver",
    "FactBackedPeriodResolver",
    "as_of_label",
    "duration_window",
    "fy_label",
    "natural_basis",
    "parse_quarter_label",
    "period_incompatible",
    "period_unavailable",
    "shift_years",
]
