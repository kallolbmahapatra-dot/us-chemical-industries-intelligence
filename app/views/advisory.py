"""Visitor advisory and data-handling notice (readable at any time, not only before the first question)."""

from __future__ import annotations

import streamlit as st

from app import state
from app.components.advisory import render_gate
from app.components.guard import call
from app.components.layout import footer, page_header

adv = call(lambda: state.client().get_advisory(), what="The visitor advisory")
page_header("Visitor advisory", "How your questions are handled. No account is needed; anonymous does not mean no data is processed.", fetched=adv)
if adv is not None:
    accepted = render_gate(adv.data, key="cii-adv-page")
    if accepted:
        st.success("You have accepted this version of the advisory for this session.", icon=":material/check_circle:")
footer(adv)
