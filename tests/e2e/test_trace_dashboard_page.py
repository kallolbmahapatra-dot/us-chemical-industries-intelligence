"""Trace dashboard page (contract 1.4.0) in mock mode: an answered question shows up as a trace with its spans,
tool calls, evidence and the anonymous aggregate; before the advisory is accepted the page only explains why."""

from __future__ import annotations

from tests.ui_support import accept_advisory, all_text, goto


def test_before_acceptance_the_page_explains_that_traces_belong_to_a_session(app):
    goto(app, "traces")
    text = all_text(app)
    assert "Accept the visitor advisory on the Assistant page first." in text
    assert "Execution timeline" not in text


def test_an_answered_question_is_listed_and_opened_as_a_trace(app):
    accept_advisory(app)
    app.chat_input(key="cii-composer").set_value("What raw-material and energy-cost risks are identified?").run()
    assert not app.exception
    goto(app, "traces")
    text = all_text(app)
    picker = app.selectbox(key="cii-trace-pick")
    assert len(picker.options) == 1 and "raw-material" in picker.options[0]
    for heading in ("Execution timeline", "Tool calls", "Evidence and provenance", "Validation and model usage", "Final answer"):
        assert heading in text, heading
    assert "most recent runs of all visitors" in text  # the anonymous aggregate tab
    assert "Demo fixture" in text  # mock traces are labelled as synthetic
