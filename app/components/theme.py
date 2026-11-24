"""Injects the CII design system. Only static, code-owned CSS is passed to `st.html` (no content)."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

THEME_DIR = Path(__file__).resolve().parent.parent / "theme"
STYLESHEETS = ("tokens.css", "base.css", "components.css")

# Applied when the viewer turns on "Reduce motion" in Settings (in addition to prefers-reduced-motion).
REDUCE_MOTION_CSS = """
*, *::before, *::after {
  animation-duration: 0.01ms !important; animation-iteration-count: 1 !important;
  transition-duration: 0.01ms !important; scroll-behavior: auto !important;
}
"""


def _base_css() -> str:
    # Read on each run (three small files) so stylesheet edits apply without restarting the server.
    return "\n".join((THEME_DIR / name).read_text(encoding="utf-8") for name in STYLESHEETS)


def inject_theme(*, reduce_motion: bool = False) -> None:
    css = _base_css()
    if reduce_motion:
        css += REDUCE_MOTION_CSS
    st.html(f"<style>{css}</style>")
