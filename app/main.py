"""CII Streamlit entry point: page config, design system, navigation rail and routing.

Run from the repository root:  uv run streamlit run app/main.py
Architecture: Streamlit UI → cii.app_services → domain services → adapters (ADR-0004). This package imports
only `cii.app_services` and `cii.contracts` (enforced by tests/unit/test_architecture.py).
"""

from __future__ import annotations

import streamlit as st

from app.components import state, theme
from app.components.nav import PAGES
from app.components.shell import render_rail

st.set_page_config(
    page_title="CII · Research Workspace",
    page_icon=":material/science:",
    layout="wide",
    initial_sidebar_state="auto",
    menu_items={
        "Get help": None,
        "Report a bug": None,
        "About": "Chemical Industries Intelligence (CII) — factual analysis of SEC filings. Not investment advice.",
    },
)

pages = {
    p.slug: st.Page(p.path, title=p.title, icon=p.icon, url_path=p.slug, default=p.slug == "research") for p in PAGES
}
current = st.navigation(list(pages.values()), position="hidden")
current_slug = next((slug for slug, pg in pages.items() if pg.url_path == current.url_path), "research")

state.services()  # builds the service bundle (or stops with a clear error)
theme.inject_theme(reduce_motion=state.reduce_motion())
render_rail(current_slug)
current.run()
