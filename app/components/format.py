"""Display formatting only: dates, times, money, ratios, labels. Never computes a financial value.

Values arrive as decimal strings from the backend and are parsed with :class:`~decimal.Decimal`; formatting
rounds for *display* and never feeds back into any calculation.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
EM_DASH = "—"
MINUS = "−"


def fmt_date(d: date | None) -> str:
    return d.isoformat() if d else EM_DASH


def fmt_et(dt: datetime | None) -> str:
    """Absolute time in US Eastern, the timezone EDGAR uses."""
    return dt.astimezone(ET).strftime("%Y-%m-%d %H:%M ET") if dt else EM_DASH


def fmt_utc(dt: datetime | None) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC") if dt else EM_DASH


def relative(dt: datetime | None, now: datetime | None = None) -> str:
    if dt is None:
        return "never"
    now = now or datetime.now(UTC)
    secs = max(0, int((now - dt).total_seconds()))
    if secs < 60:
        return "just now"
    if secs < 3600:
        return f"{secs // 60} min ago"
    if secs < 86400:
        return f"{secs // 3600} h ago"
    return f"{secs // 86400} d ago"


def age_label(seconds: int) -> str:
    if seconds < 5:
        return "just now"
    if seconds < 60:
        return f"{seconds} s old"
    if seconds < 3600:
        return f"{seconds // 60} min old"
    return f"{seconds // 3600} h old"


def to_decimal(value: str | None) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(value)
    except (InvalidOperation, ValueError):
        return None


def _signed(v: Decimal, body: str) -> str:
    return f"{MINUS}{body}" if v < 0 else body


def fmt_usd(value: str | None, *, currency: str | None = "USD") -> str:
    """Whole-unit money scaled to $K/$M/$B with a true minus sign, e.g. ``$6,420.0M``. None -> em dash."""
    v = to_decimal(value)
    if v is None:
        return EM_DASH
    sym = {"USD": "$", "EUR": "€", "GBP": "£"}.get(currency or "USD", "")
    suffix_code = "" if sym else f" {currency}"
    a = abs(v)
    for limit, div, tag in ((Decimal(10) ** 9, Decimal(10) ** 9, "B"), (Decimal(10) ** 6, Decimal(10) ** 6, "M"), (Decimal(10) ** 3, Decimal(10) ** 3, "K")):
        if a >= limit:
            scaled = (a / div).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
            return _signed(v, f"{sym}{scaled:,}{tag}{suffix_code}")
    return _signed(v, f"{sym}{a.quantize(Decimal(1), rounding=ROUND_HALF_UP):,}{suffix_code}")


def fmt_metric(value: str | None, unit: str | None, *, currency: str | None = "USD") -> str:
    """Format a backend metric by its unit: usd, percent (points), ratio, multiple, days, shares, pure."""
    v = to_decimal(value)
    if v is None or unit is None:
        return EM_DASH
    if unit == "usd":
        return fmt_usd(value, currency=currency)
    if unit == "percent":
        return _signed(v, f"{abs(v).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)}%")
    if unit in ("ratio", "multiple"):
        body = f"{abs(v).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)}"
        return _signed(v, body + ("×" if unit == "multiple" else ""))
    if unit == "days":
        return _signed(v, f"{abs(v).quantize(Decimal(1), rounding=ROUND_HALF_UP)} d")
    return _signed(v, f"{abs(v).quantize(Decimal(1), rounding=ROUND_HALF_UP):,}")


def fmt_exact(value: str | None) -> str:
    """A reported value exactly as filed, with thousands separators ("8,752,000,000", "-2.34")."""
    v = to_decimal(value)
    return EM_DASH if v is None else f"{v:,f}"


def fmt_int(n: int | None) -> str:
    return EM_DASH if n is None else f"{n:,}"


def fmt_question_limit(limits: object) -> str:
    """The visitor's research-question limit as the backend enforces it (contract 1.2.0 ``queries_per_hour``).

    Older backends report only ``queries_per_minute``, which is then shown as such.
    """
    per_hour = getattr(limits, "queries_per_hour", None)
    if per_hour:
        return f"{per_hour} question{'s' if per_hour != 1 else ''} per hour"
    per_minute = getattr(limits, "queries_per_minute", 1)
    return f"{per_minute} question{'s' if per_minute != 1 else ''} per minute"


def fmt_bytes(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:,.0f} {unit}" if unit == "B" else f"{size:,.1f} {unit}"
        size /= 1024
    return f"{n} B"


def title_code(code: str) -> str:
    return code.replace("_", " ").capitalize()


def period_range(start: date | None, end: date | None) -> str:
    if start and end:
        return f"{start.isoformat()} → {end.isoformat()}"
    return f"as of {end.isoformat()}" if end else EM_DASH


JOB_KINDS = {
    "catalogue_refresh": "Catalogue refresh",
    "availability_check": "Availability check",
    "filing_ingest": "Filing ingest",
    "xbrl_extract": "XBRL extract",
    "index_build": "Index build",
}


def job_kind(kind: str) -> str:
    return JOB_KINDS.get(kind, title_code(kind))
