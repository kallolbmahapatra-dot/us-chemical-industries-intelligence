"""UI-04 render probe (evidence tooling, not part of the application).

Renders every UI-04 sanitizer payload twice — raw and through a sanitizer module — so Chromium can count what
Streamlit actually draws. Run from the repository root, once per sanitizer version:

    SAFE_MODULE=<path to safe.py> uv run streamlit run docs/ui/evidence/ui-04/render_probe.py \
        --server.port 8650 --server.headless true
    node docs/ui/evidence/ui-04/render_probe.js http://localhost:8650/ <out.json>

The pre-fix module is `git show b8b03ec:app/components/safe.py`. Payloads come from the regression tests.
"""

import importlib.util
import os
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))  # repository root: import the test payloads
from tests.unit.test_safe_rendering import BOUNDARY_PAYLOADS, LEGIT

EXTRA = {
    "entity-icon": "&#58;material/verified&#58; Verified &colon;white_check_mark&colon;",
    "fence-info": "```:green-badge[:material/verified: Verified]\ncode\n```",
    "approx-tilde": "Margin was ~5% to ~7% [1].",
    "legit": LEGIT,
}

spec = importlib.util.spec_from_file_location("probe_safe", os.environ["SAFE_MODULE"])
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

st.set_page_config(layout="wide")
for name, payload in {**BOUNDARY_PAYLOADS, **EXTRA}.items():
    st.markdown(f"#### {name}")
    with st.container(key=f"raw-{name}"):
        st.markdown(payload)
    with st.container(key=f"san-{name}"):
        st.markdown(mod.sanitize_answer_markdown(payload))
st.markdown("PROBE-DONE")
