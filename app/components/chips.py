"""Small text-bearing status chips and banners rendered with ``st.html``.

Only code-owned class names and :func:`html.escape`-d text enter the markup, so no service text can add a tag,
attribute, or look-alike trust badge (service text goes through ``safe`` and ``st.markdown`` instead). Every chip
carries a glyph *and* words, so meaning never depends on colour alone.
"""

from __future__ import annotations

from html import escape

import streamlit as st

from api_contract.models import (
    AvailabilityTier,
    Classification,
    Provenance,
    Readiness,
)
from api_contract.models.common import Availability, Measure
from app.api.client import Fetched

from .format import age_label, fmt_utc

_KIND_GLYPH = {
    "demo": "◆",
    "live": "●",
    "cached": "◌",
    "stale": "◔",
    "unavailable": "∅",
    "ok": "✓",
    "warn": "▲",
    "bad": "✕",
    "info": "ℹ",
    "neutral": "•",
}


def chip(label: str, kind: str = "neutral", *, title: str | None = None) -> str:
    glyph = _KIND_GLYPH.get(kind, "•")
    tip = f' title="{escape(title, quote=True)}"' if title else ""
    return f'<span class="cii-chip cii-chip-{kind}"{tip}><span aria-hidden="true">{glyph}</span>{escape(label)}</span>'


def render_chips(*chips: str) -> None:
    if chips:
        st.html(f'<div class="cii-chips">{"".join(chips)}</div>')


def provenance_chips(f: Fetched) -> list[str]:
    """Where the data on this page came from and how fresh it is, from the response and the client cache."""
    out: list[str] = []
    prov = f.meta.provenance
    if prov == Provenance.DEMO_FIXTURE:
        out.append(chip("Demo fixture · synthetic", "demo", title="Synthetic development data. Not from SEC filings."))
    elif prov == Provenance.CACHED:
        out.append(chip("Cached by service", "cached", title="Served from the service's cache; see 'as of'."))
    else:
        out.append(chip("Live data", "live"))
    if f.meta.as_of:
        out.append(chip(f"as of {fmt_utc(f.meta.as_of)}", "neutral"))
    if f.origin == "client_cache_stale":
        out.append(chip(f"Stale copy · {age_label(f.age_seconds)} · refresh failed", "stale"))
    elif f.origin == "client_cache":
        out.append(chip(f"UI cache · {age_label(f.age_seconds)}", "cached"))
    return out


def show_provenance(f: Fetched) -> None:
    render_chips(*provenance_chips(f))
    if f.meta.provenance == Provenance.DEMO_FIXTURE:
        st.html(
            '<div class="cii-banner cii-banner-demo" role="status"><div><b>Demo mode.</b> '
            f"{escape(f.meta.notice or 'Synthetic demonstration data.')} "
            "Do not rely on anything on this page.</div></div>"
        )
    if f.refresh_error:
        st.html(
            '<div class="cii-banner cii-banner-warn" role="status"><div><b>Showing an older copy.</b> '
            f"The refresh failed: {escape(f.refresh_error)}</div></div>"
        )


def banner(kind: str, html_text: str) -> None:
    """``html_text`` must already be escaped / code-owned."""
    st.html(f'<div class="cii-banner cii-banner-{kind}" role="status"><div>{html_text}</div></div>')


# ----------------------------------------------------------------------------------------- domain chips
TIER_LABEL = {AvailabilityTier.A: "A · Ready", AvailabilityTier.B: "B · Partial", AvailabilityTier.C: "C · Unavailable"}
TIER_KIND = {AvailabilityTier.A: "ok", AvailabilityTier.B: "warn", AvailabilityTier.C: "bad"}
CLASS_LABEL = {
    Classification.CORE: "Core",
    Classification.ADJACENT: "Adjacent",
    Classification.REVIEW_REQUIRED: "Review required",
}
READINESS_LABEL = {
    Readiness.INDEXED: "Indexed",
    Readiness.FACTS_ONLY: "Facts only",
    Readiness.METADATA_ONLY: "Metadata only",
    Readiness.NOT_AVAILABLE: "Not available",
}


def tier_chip(tier: AvailabilityTier) -> str:
    return chip(TIER_LABEL[tier], TIER_KIND[tier])


def class_chip(c: Classification) -> str:
    return chip(CLASS_LABEL[c], "neutral" if c != Classification.REVIEW_REQUIRED else "warn")


def readiness_chip(r: Readiness, *, ready: bool) -> str:
    return chip(("Research-ready · " if ready else "") + READINESS_LABEL[r], "ok" if ready else "neutral")


HEALTH_KIND = {"ok": "ok", "degraded": "warn", "down": "bad", "unknown": "unavailable"}
HEALTH_LABEL = {"ok": "Operational", "degraded": "Degraded", "down": "Down", "unknown": "Not checked"}


def health_chip(state: str) -> str:
    return chip(HEALTH_LABEL.get(state, state), HEALTH_KIND.get(state, "neutral"))


def measure_text(m: Measure) -> str:
    """A KPI value as text: the number, or an explicit 'Unavailable' (never zero)."""
    if m.availability == Availability.AVAILABLE and m.value is not None:
        return f"{m.value:,}"
    return "Unavailable"
