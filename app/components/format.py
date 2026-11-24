"""Display formatting: dates, times, money and labels (tabular, unambiguous)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")


def fmt_date(d: date | None) -> str:
    return d.isoformat() if d else "—"


def fmt_et(dt: datetime | None) -> str:
    """Absolute time in US Eastern (J §3.2 'Last checked … absolute (ET)')."""
    if dt is None:
        return "—"
    return dt.astimezone(ET).strftime("%Y-%m-%d %H:%M ET")


def fmt_time(dt: datetime | None) -> str:
    if dt is None:
        return ""
    return dt.astimezone(ET).strftime("%H:%M ET")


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


def fmt_usd_m(value: Decimal | None, decimals: int = 1) -> str:
    """USD in millions with thousands separators and a true minus sign, e.g. '$6,420.5M'."""
    if value is None:
        return "—"
    v = (value / Decimal(1_000_000)).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    sign = "−" if v < 0 else ""
    return f"{sign}${abs(v):,}M"


def fmt_bytes(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:,.0f} {unit}" if unit == "B" else f"{size:,.1f} {unit}"
        size /= 1024
    return f"{n} B"


def title_case_code(code: str) -> str:
    return code.replace("_", " ").capitalize()


def period_range(start: date | None, end: date | None) -> str:
    if start and end:
        return f"{start.isoformat()} → {end.isoformat()}"
    return f"as of {end.isoformat()}" if end else "—"
