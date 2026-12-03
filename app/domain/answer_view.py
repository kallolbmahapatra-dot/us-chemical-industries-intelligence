"""How a research answer is laid out (UI rework, remediation of 2026-12-02).

``app.components.answer`` draws; this module decides what is drawn, from the structured contract only
(``ResearchAnswer``), so the rules are pure and tested:

* **One availability notice.** Every overdue-availability warning of an answer becomes one notice. A current
  backend sends one grouped warning; an answer from an older backend (or one stored before the change) sends
  one per issuer with texts that differ in the check time, and the notice is then written from the answer's
  structured freshness records (``IssuerFreshness.availability_checked_at``), never by editing warning text.
* **Key metrics.** Each engine result appears once, in a table: one row per metric (and per definition, so
  "net income" and "net income including noncontrolling interests" never share a row), one column per issuer
  and period, values in the row's single unit and scale, negatives with a true minus sign, and each row marked
  *Reported* (a value as filed) or *Calculated* (a formula over filed values).
* **Evidence by company.** Citations are grouped by issuer, then by filing (form, period, filing date).
* **No raw Markdown tables.** A statement that carries a Markdown pipe table is split into its prose and a
  table drawn as a table.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Literal

from api_contract.models import CalculationResult, Citation, ResearchAnswer

Severity = Literal["info", "caution", "critical"]
AVAILABILITY_CODES = frozenset({"STALE_AVAILABILITY", "AVAILABILITY_STALE"})
AVAILABILITY_TITLE = "Availability check overdue"
_SEVERITY_RANK = {"info": 0, "caution": 1, "critical": 2}
MINUS = "−"
NOT_IN_ANSWER = "—"


def short_name(name: str) -> str:
    """"Meridian Polymers Corp (DEMO)" -> "Meridian Polymers Corp"."""
    return name.split(" (")[0]


def issuer_names(answer: ResearchAnswer) -> dict[str, str]:
    """CIK -> display name, from every structured record of the answer."""
    names: dict[str, str] = {}
    for cik, name in (
        *((f.cik, f.issuer_name) for f in answer.freshness),
        *((c.cik, c.issuer_name) for c in answer.calculations),
        *((c.cik, c.issuer_name) for c in answer.citations),
        *((x.cik, x.name) for x in answer.context.excluded),
    ):
        names.setdefault(cik, short_name(name))
    return names


def join_names(names: Sequence[str]) -> str:
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def sentence(text: str) -> str:
    """End ``text`` with one full stop: issuer names such as "DOW INC." already carry one."""
    text = text.rstrip()
    return text if text.endswith((".", "!", "?")) else f"{text}."


# ------------------------------------------------------------------------------------------------ notices


@dataclass(frozen=True)
class Notice:
    code: str
    title: str
    message: str
    severity: Severity
    applies_to: tuple[str, ...] = ()


def _stamp(value: datetime | None) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC") if value else "never checked"


def availability_notice(answer: ResearchAnswer) -> Notice | None:
    """The answer's one availability notice, or None when no issuer's availability check is overdue."""
    found = [w for w in answer.warnings if w.code in AVAILABILITY_CODES]
    if not found:
        return None
    severity: Severity = max((w.severity for w in found), key=_SEVERITY_RANK.__getitem__)
    names = issuer_names(answer)
    ciks = list(dict.fromkeys(w.cik for w in found if w.cik))
    messages = list(dict.fromkeys(w.message for w in found))
    if len(messages) == 1:
        return Notice(found[0].code, AVAILABILITY_TITLE, messages[0], severity, tuple(names.get(c, f"CIK {c}") for c in ciks))
    # several per-issuer texts: one notice, written from the structured freshness records
    freshness = {f.cik: f for f in answer.freshness}
    parts = []
    for cik in ciks:
        record = freshness.get(cik)
        parts.append(f"{names.get(cik, f'CIK {cik}')} ({_stamp(record.availability_checked_at if record else None)})")
    message = (
        f"SEC filing availability was last checked more than 48 hours ago for {join_names(parts)}, so a filing made "
        "since then would not be included yet. The figures and passages shown come from the filings already loaded."
    )
    if len(message) > 400:
        message = (
            f"SEC filing availability was last checked more than 48 hours ago for {len(ciks)} companies, so a filing "
            "made since then would not be included yet. Each company's check time is listed under Scope and data "
            "freshness."
        )
    return Notice(found[0].code, AVAILABILITY_TITLE, message, severity)


def other_notices(answer: ResearchAnswer, titles: dict[str, str] | None = None) -> list[Notice]:
    """Every other warning once per distinct (severity, code, message), with the issuers it applies to."""
    names = issuer_names(answer)
    merged: dict[tuple[str, str, str], list[str]] = {}
    for w in answer.warnings:
        if w.code in AVAILABILITY_CODES:
            continue
        affected = merged.setdefault((w.severity, w.code, w.message), [])
        if w.cik and w.cik not in affected:
            affected.append(w.cik)
    titles = titles or {}
    return [
        Notice(code, titles.get(code, code.replace("_", " ").title()), message, severity,  # type: ignore[arg-type]
               tuple(names.get(c, f"CIK {c}") for c in ciks))
        for (severity, code, message), ciks in merged.items()
    ]


# ------------------------------------------------------------------------------------------------ metrics

Basis = Literal["Reported", "Calculated"]
_OPERATOR = re.compile(r"[/*+×÷]|\s-\s")
_COMPUTED = ("ok", "ok_with_warnings")
_STATUS_TEXT = {"not_computable": "Not available", "not_meaningful": "Not meaningful", "conflict": "Conflicting data"}
# The same statuses in the calculation trace, where the calculation itself is the subject.
NOT_COMPUTED_TEXT = {"not_computable": "Not computable", "not_meaningful": "Not meaningful", "conflict": "Conflicting data"}


def basis(calc: CalculationResult) -> Basis:
    """*Reported*: one filed value, shown as filed. *Calculated*: a formula over filed values."""
    return "Calculated" if _OPERATOR.search(calc.formula) or len(calc.inputs) > 1 else "Reported"


def unique_calculations(answer: ResearchAnswer) -> list[CalculationResult]:
    """Each engine result once, in answer order."""
    seen: dict[str, CalculationResult] = {}
    for calc in answer.calculations:
        seen.setdefault(calc.calculation_id, calc)
    return list(seen.values())


@dataclass(frozen=True)
class MetricColumn:
    cik: str
    issuer: str
    period: str


@dataclass(frozen=True)
class MetricCell:
    text: str
    available: bool
    negative: bool = False
    flagged: bool = False
    citation_labels: tuple[str, ...] = ()
    calculation_id: str | None = None


@dataclass(frozen=True)
class MetricRow:
    label: str
    basis: Basis
    unit: str
    cells: tuple[MetricCell | None, ...]


@dataclass(frozen=True)
class MetricTable:
    columns: tuple[MetricColumn, ...]
    rows: tuple[MetricRow, ...]


def _decimal(value: str | None) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(value)
    except (InvalidOperation, ValueError):
        return None


def _signed(v: Decimal, body: str) -> str:
    return f"{MINUS}{body}" if v < 0 else body


def _scale(calcs: Iterable[CalculationResult]) -> tuple[str, Decimal, int]:
    """(unit label, divisor, decimals) shared by one row, so its values line up and compare."""
    computed = [c for c in calcs if c.status in _COMPUTED and c.unit is not None]
    if not computed:
        return "", Decimal(1), 0
    unit = computed[0].unit
    biggest = max((abs(v) for c in computed if (v := _decimal(c.value)) is not None), default=Decimal(0))
    if unit == "usd":
        currency = computed[0].currency or "USD"
        return (f"{currency} millions", Decimal(10) ** 6, 1) if biggest >= Decimal(10) ** 6 else (currency, Decimal(1), 2)
    if unit == "shares":
        return ("millions of shares", Decimal(10) ** 6, 1) if biggest >= Decimal(10) ** 6 else ("shares", Decimal(1), 0)
    return {"percent": ("%", Decimal(1), 1), "ratio": ("ratio", Decimal(1), 2), "multiple": ("×", Decimal(1), 2),
            "days": ("days", Decimal(1), 0)}.get(unit or "", ("", Decimal(1), 2))


def _cell(calc: CalculationResult, divisor: Decimal, decimals: int, currency: str | None) -> MetricCell:
    labels = tuple(calc.citation_labels)
    if calc.status not in _COMPUTED:
        return MetricCell(_STATUS_TEXT.get(calc.status, "Not available"), False, citation_labels=labels, calculation_id=calc.calculation_id)
    v = _decimal(calc.value)
    if v is None:
        return MetricCell("Not available", False, citation_labels=labels, calculation_id=calc.calculation_id)
    scaled = (abs(v) / divisor).quantize(Decimal(1).scaleb(-decimals))
    text = _signed(v, f"{scaled:,}")
    if calc.unit == "usd" and currency and (calc.currency or "USD") != currency:
        text += f" {calc.currency}"  # a different currency in the same row says so in the cell
    return MetricCell(text, True, negative=v < 0, flagged=calc.status == "ok_with_warnings" or bool(calc.warnings),
                      citation_labels=labels, calculation_id=calc.calculation_id)


def metric_table(answer: ResearchAnswer) -> MetricTable | None:
    """The answer's engine results as one table, or None when it has none."""
    calcs = unique_calculations(answer)
    if not calcs:
        return None
    names = issuer_names(answer)
    periods: dict[str, list[str]] = {}
    for calc in calcs:
        if calc.period is not None and calc.period.label not in periods.setdefault(calc.cik, []):
            periods[calc.cik].append(calc.period.label)

    def column_key(calc: CalculationResult) -> tuple[str, str]:
        if calc.period is not None:
            return calc.cik, calc.period.label
        known = periods.get(calc.cik, [])
        return calc.cik, known[0] if len(known) == 1 else "period not stated"

    columns: dict[tuple[str, str], MetricColumn] = {}
    rows: dict[tuple[str, str], list[CalculationResult]] = {}
    for calc in calcs:
        key = column_key(calc)
        columns.setdefault(key, MetricColumn(calc.cik, names.get(calc.cik, short_name(calc.issuer_name)), key[1]))
        rows.setdefault((calc.metric_id, calc.label), []).append(calc)
    order = list(columns)
    built: list[MetricRow] = []
    for (_, label), members in rows.items():
        unit, divisor, decimals = _scale(members)
        currency = next((c.currency or "USD" for c in members if c.unit == "usd" and c.status in _COMPUTED), None)
        cells: list[MetricCell | None] = [None] * len(order)
        for calc in members:
            index = order.index(column_key(calc))
            if cells[index] is None:
                cells[index] = _cell(calc, divisor, decimals, currency)
        built.append(MetricRow(label, basis(members[0]), unit, tuple(cells)))
    return MetricTable(tuple(columns.values()), tuple(built))


# ------------------------------------------------------------------------------------------------ evidence


@dataclass(frozen=True)
class FilingGroup:
    form: str
    accession: str
    filing_date: date
    period_end: date | None
    citations: tuple[Citation, ...]

    @property
    def title(self) -> str:
        """"10-K · fiscal year ended 2025-12-31 · filed 2026-02-03"."""
        span = {"10-K": "fiscal year", "10-K/A": "fiscal year", "20-F": "fiscal year", "10-Q": "quarter", "10-Q/A": "quarter"}.get(self.form, "period")
        ended = f" · {span} ended {self.period_end.isoformat()}" if self.period_end else ""
        return f"{self.form}{ended} · filed {self.filing_date.isoformat()}"


@dataclass(frozen=True)
class CompanyEvidence:
    cik: str
    name: str
    filings: tuple[FilingGroup, ...]

    @property
    def citation_count(self) -> int:
        return sum(len(f.citations) for f in self.filings)


def evidence_by_company(answer: ResearchAnswer) -> list[CompanyEvidence]:
    """Citations grouped by issuer (in scope order), then by filing (in citation order)."""
    names = issuer_names(answer)
    by_issuer: dict[str, dict[str, list[Citation]]] = {}
    for c in answer.citations:
        by_issuer.setdefault(c.cik, {}).setdefault(c.accession, []).append(c)
    scope = {cik: n for n, cik in enumerate(answer.context.effective)}
    ordered = sorted(by_issuer, key=lambda cik: (scope.get(cik, len(scope)), list(by_issuer).index(cik)))
    out = []
    for cik in ordered:
        filings = tuple(
            FilingGroup(cites[0].form.value, accession, cites[0].filing_date, cites[0].period_end, tuple(cites))
            for accession, cites in by_issuer[cik].items()
        )
        out.append(CompanyEvidence(cik, names.get(cik, f"CIK {cik}"), filings))
    return out


# ------------------------------------------------------------------------------------------------ text

_TABLE_LINE = re.compile(r"^\s*\|.*\|\s*$")
_SEPARATOR = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")


@dataclass(frozen=True)
class TextPart:
    kind: Literal["text", "table"]
    text: str = ""
    header: tuple[str, ...] = ()
    rows: tuple[tuple[str, ...], ...] = ()


def _cells(line: str) -> tuple[str, ...]:
    return tuple(cell.strip() for cell in line.strip().strip("|").split("|"))


def split_tables(text: str) -> list[TextPart]:
    """``text`` as prose and tables: a Markdown pipe table (header, separator, rows) becomes a table part, so
    the reader never sees raw pipes and dashes."""
    lines = text.replace("\r\n", "\n").split("\n")
    parts: list[TextPart] = []
    prose: list[str] = []
    i = 0
    while i < len(lines):
        if i + 1 < len(lines) and _TABLE_LINE.match(lines[i]) and _SEPARATOR.match(lines[i + 1]):
            if any(p.strip() for p in prose):
                parts.append(TextPart("text", " ".join(" ".join(prose).split())))
            prose = []
            header = _cells(lines[i])
            i += 2
            rows: list[tuple[str, ...]] = []
            while i < len(lines) and _TABLE_LINE.match(lines[i]):
                row = _cells(lines[i])
                rows.append(row[: len(header)] + ("",) * (len(header) - len(row)))
                i += 1
            parts.append(TextPart("table", header=header, rows=tuple(rows)))
            continue
        prose.append(lines[i])
        i += 1
    if any(p.strip() for p in prose) or not parts:
        parts.append(TextPart("text", " ".join(" ".join(prose).split())))
    return parts


__all__ = [
    "AVAILABILITY_CODES",
    "AVAILABILITY_TITLE",
    "CompanyEvidence",
    "FilingGroup",
    "MetricCell",
    "MetricColumn",
    "MetricRow",
    "MetricTable",
    "Notice",
    "TextPart",
    "availability_notice",
    "basis",
    "evidence_by_company",
    "issuer_names",
    "join_names",
    "metric_table",
    "other_notices",
    "short_name",
    "split_tables",
    "unique_calculations",
]
