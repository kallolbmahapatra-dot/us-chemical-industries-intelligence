"""Process-wide runtime: settings and the shared API client.

The client (and its public-data cache) is shared by every browser session in the process; it holds no visitor
state. Per-visitor state lives in ``st.session_state`` (see ``app.state``), which Streamlit isolates per session.
"""

from __future__ import annotations

import streamlit as st

from app.api.client import CiiApiClient
from app.api.factory import build_client
from app.config import UiSettings, load_settings


@st.cache_resource(show_spinner=False)
def shared_settings() -> UiSettings:
    return load_settings()


@st.cache_resource(show_spinner=False)
def shared_client() -> CiiApiClient:
    return build_client(shared_settings())
