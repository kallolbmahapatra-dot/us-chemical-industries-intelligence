"""CII Streamlit entry point: page config, theme, navigation and the global selection panel.

The assistant (``views/research.py``) is the landing page; the other pages are the data behind its answers.

Run from the repository root:  ``uv run streamlit run app/main.py``  (set ``CII_UI_API_MODE=live`` and
``CII_API_BASE_URL`` to use a real backend; the default is the synthetic mock backend).

Boundary: ``app/`` talks to the backend only through ``app.api.client.CiiApiClient`` (HTTP API v1, see
``docs/api/cii-api-v1.yaml``). It imports nothing from ``cii``. ``tests/unit/test_architecture.py`` enforces this.
"""

from __future__ import annotations

import logging
from pathlib import Path

import streamlit as st

from app import runtime, state
from app.api import visitor_address
from app.components import selection
from app.components.chips import chip as chip_html
from app.components.layout import inject_theme

st.set_page_config(
    page_title="CII · Chemical Industries Intelligence",
    page_icon=":material/science:",
    layout="wide",
    # "auto": open beside the chat on a desktop, closed on a phone (where an open sidebar would cover the page).
    initial_sidebar_state="auto",
    menu_items={
        "Get help": None,
        "Report a bug": None,
        "About": "Chemical Industries Intelligence (CII) — factual analysis of SEC filings. Not investment advice.",
    },
)

BRAND_DIR = Path(__file__).resolve().parent / "theme" / "brand"

# The assistant is the product and the landing page; every other page is supporting data behind it.
ASSISTANT = st.Page("views/research.py", title="Assistant", icon=":material/forum:", url_path="research", default=True)
PAGES = {
    "": [ASSISTANT],
    "Companies": [
        st.Page("views/explorer.py", title="Issuer explorer", icon=":material/apartment:", url_path="explorer"),
        st.Page("views/issuer.py", title="Issuer detail", icon=":material/domain:", url_path="issuer"),
    ],
    "Analysis": [
        st.Page("views/comparison.py", title="Company comparison", icon=":material/compare_arrows:", url_path="comparison"),
        st.Page("views/financials.py", title="Financial analysis", icon=":material/query_stats:", url_path="financials"),
    ],
    "Data & evidence": [
        st.Page("views/dashboard.py", title="Coverage dashboard", icon=":material/space_dashboard:", url_path="dashboard"),
        st.Page("views/filings.py", title="Filings & evidence", icon=":material/description:", url_path="filings"),
    ],
    "System": [
        st.Page("views/traces.py", title="Trace dashboard", icon=":material/timeline:", url_path="traces"),
        st.Page("views/status.py", title="System & data status", icon=":material/monitor_heart:", url_path="status"),
        st.Page("views/advisory.py", title="Visitor advisory", icon=":material/gavel:", url_path="advisory"),
    ],
}

# Per script run: remember this visitor's address (from the proxy chain) so the backend can rate-limit visitors
# individually. Off unless CII_UI_TRUSTED_PROXY_HOPS > 0; see app/api/visitor_address.py.
_ui = runtime.shared_settings()
if _ui.trusted_proxy_hops > 0 or _ui.diagnose_forwarded_for:
    try:
        _headers = st.context.headers
        if _ui.trusted_proxy_hops > 0:
            visitor_address.bind_from_headers(_headers, _ui.trusted_proxy_hops)
        if _ui.diagnose_forwarded_for and not st.session_state.get("_xff_diagnosed"):
            st.session_state["_xff_diagnosed"] = True  # once per browser session; logs a number, never an address
            logging.getLogger("cii.ui.diagnostics").warning(
                "diagnostic: this visit carried %d X-Forwarded-For entries; "
                "set CII_UI_TRUSTED_PROXY_HOPS to this value for an ordinary visit",
                visitor_address.forwarded_entry_count(_headers),
            )
    except Exception:  # noqa: BLE001 - no connection context: forward no address rather than fail the page
        visitor_address.bind(None)

# Streamlit's own sidebar navigation, not hand-drawn page links: it is the one that closes the drawer after a tap on a
# phone, marks the current page for assistive technology and handles the keyboard. The brand sits above it as the
# logo (white on the navy rail; the dark variant shows in the top bar while the sidebar is closed, e.g. on a phone).
current = st.navigation(PAGES, position="sidebar", expanded=True)
inject_theme()
st.logo(str(BRAND_DIR / "cii-wordmark-light.svg"), size="large", icon_image=str(BRAND_DIR / "cii-wordmark-dark.svg"))

with st.sidebar:
    caps = state.capabilities()
    if caps is None:
        st.html(chip_html("Backend unreachable", "bad"))
    elif caps.data.service_mode == "demo_fixture":
        st.html(chip_html("Demo mode · synthetic data", "demo", title="Every figure on every page is fictional."))
    else:
        st.html(chip_html("Live data", "live"))
    if st.button("New chat", key="cii-new-chat", icon=":material/add_comment:", width="stretch"):
        state.new_conversation()
        st.switch_page(ASSISTANT)
    st.divider()
    selection.render_panel(state.catalogue_index())
    st.divider()
    st.caption("Factual analysis of SEC filings. Not investment advice.")

current.run()
