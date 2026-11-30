"""Page chrome: theme injection, page header, footer and the global navigation sidebar content."""

from __future__ import annotations

from html import escape
from pathlib import Path

import streamlit as st

from app.api.client import Fetched

from .chips import provenance_chips, render_chips, show_provenance
from .format import fmt_utc

THEME_DIR = Path(__file__).resolve().parent.parent / "theme"
STYLESHEETS = ("tokens.css", "base.css", "components.css")
DISCLAIMER = "Factual analysis of SEC filings. Not investment advice."


def inject_theme() -> None:
    css = "\n".join((THEME_DIR / name).read_text(encoding="utf-8") for name in STYLESHEETS)
    st.html(f"<style>{css}</style>")


def page_header(title: str, subtitle: str | None = None, *, fetched: Fetched | None = None, chips: bool = True) -> None:
    """The page's h1, an optional one-line purpose, and (when data was loaded) its provenance and freshness."""
    st.title(title)
    if subtitle:
        st.caption(subtitle)
    if fetched is not None and chips:
        show_provenance(fetched)


def freshness_line(fetched: Fetched | None) -> None:
    if fetched is not None:
        render_chips(*provenance_chips(fetched))


def footer(fetched: Fetched | None = None) -> None:
    freshness = ""
    source = "Source: SEC EDGAR filings."
    if fetched is not None:
        label = {"demo_fixture": "demo fixture", "live": "live", "cached": "service cache"}[fetched.meta.provenance.value]
        freshness = f"Data: {escape(label)} · generated {escape(fmt_utc(fetched.meta.generated_at))}"
        if fetched.meta.provenance.value == "demo_fixture":
            source = "Source: synthetic demo fixtures, not SEC filings."
    st.html(
        f'<div class="cii-footer"><span>{escape(DISCLAIMER)} {escape(source)}</span>'
        f"<span>{freshness}</span></div>"
    )
