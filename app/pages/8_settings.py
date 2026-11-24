"""Settings & system status — availability, display preferences and labelled demo scenarios (J §10)."""

from __future__ import annotations

import streamlit as st

from app.components import state
from app.components.format import fmt_et
from app.components.safe import md_escape, plain
from app.components.shell import footer, page_header

page_header(
    "System",
    "Settings & status",
    "What CII is connected to right now, how the workspace behaves when a dependency is down, and your "
    "display preferences for this session.",
)

check = state.status_check()
status = check.status
left, right = st.columns([1.5, 1], gap="large")

with left:
    with st.container(key="cii-glass-primary-status"):
        st.markdown("### System availability")
        if check.failure is not None:  # configured but failing: availability unknown, not "not reported" (UI-05)
            st.warning(
                f"**System status could not be retrieved.** {check.failure.markdown()} Research chat is paused "
                "until the status can be checked.",
                icon=":material/cloud_off:",
            )
        elif status is None:
            st.caption("System status is not reported by the configured services.")
        else:
            st.markdown(
                f":violet-badge[{status.mode.value.capitalize()} mode] "
                + (
                    ":green-badge[Research chat available]"
                    if status.chat_available
                    else ":red-badge[Research chat disabled]"
                )
                + (
                    " :green-badge[Calculations available]"
                    if status.calculations_available
                    else " :red-badge[Calculations disabled]"
                )
            )
            if status.chat_unavailable_reason:
                st.warning(md_escape(status.chat_unavailable_reason), icon=":material/cloud_off:")
            colour = {"available": "green", "degraded": "orange", "unavailable": "red", "not_configured": "gray"}
            label = {
                "available": "Available",
                "degraded": "Degraded",
                "unavailable": "Unavailable",
                "not_configured": "Not connected",
            }
            for c in status.components:
                with st.container(key=f"cii-glass-secondary-comp-{c.component}"):
                    st.markdown(
                        f":{colour[c.state]}[●] **{plain(c.label)}** · :{colour[c.state]}-badge[{label[c.state]}]"
                    )
                    st.caption(md_escape(c.detail))
            st.caption(f"Catalogue as of {fmt_et(status.catalogue_as_of)} · contracts v{status.contract_version}")

    with st.container(key="cii-glass-primary-boundaries"):
        st.markdown("### Security and data boundaries")
        st.markdown(
            "- No credentials or API keys are entered, stored or displayed in this workspace.\n"
            "- The UI calls only CII application services; it never contacts SEC, the database, Qdrant or a model "
            "endpoint directly.\n"
            "- Model and filing text is rendered as Markdown with HTML disabled; SEC links are built by code and "
            "validated before display.\n"
            "- No file uploads.\n"
            + (
                "- In this demo there are no accounts and nothing is persisted: session history lives in memory only.\n"
                if state.is_demo()
                else ""
            )
            + "- Factual analysis of SEC filings. Not investment advice."
        )

with right:
    with st.container(key="cii-glass-primary-prefs"):
        st.markdown("### Display preferences")
        st.toggle(
            "Reduce motion",
            value=state.reduce_motion(),
            key="set-motion",
            on_change=lambda: state.set_reduce_motion(st.session_state["set-motion"]),
            help="Turns off transitions and animations for this session. Your system's reduced-motion "
            "setting is always respected as well.",
        )
        st.toggle(
            "Show the research context panel",
            value=state.inspector_open(),
            key="set-inspector",
            on_change=lambda: state.set_inspector_open(st.session_state["set-inspector"]),
        )

    scenario = state.services().demo_scenario
    if scenario is not None:
        with st.container(key="cii-glass-accent-scenarios"):
            st.markdown("### Demo scenarios")
            st.caption(
                "Simulate the degraded states of the UI specification (J §10). These switches only affect "
                "this demo session and are clearly labelled wherever they take effect."
            )

            def _set(attr: str, key: str) -> None:
                setattr(scenario, attr, bool(st.session_state[key]))

            st.toggle(
                "Simulate model endpoint outage",
                value=getattr(scenario, "model_endpoint_down", False),
                key="set-sim-model",
                on_change=_set,
                args=("model_endpoint_down", "set-sim-model"),
            )
            st.toggle(
                "Simulate evidence index (Qdrant) outage",
                value=getattr(scenario, "vector_store_down", False),
                key="set-sim-index",
                on_change=_set,
                args=("vector_store_down", "set-sim-index"),
            )
            st.caption(
                "Expected behaviour: research chat is disabled with an explanation; the catalogue, "
                "financial analysis and comparison pages keep working."
            )

    notice = state.demo_notice()
    if notice is not None:
        with st.container(key="cii-glass-secondary-about-demo"):
            st.markdown(f"**{md_escape(notice.headline)}**")
            st.caption(md_escape(notice.detail))
            if notice.synthetic_cik_range:
                lo, hi = notice.synthetic_cik_range
                st.caption(f"Synthetic CIKs use the unallocated range {lo}–{hi}.")

footer()
