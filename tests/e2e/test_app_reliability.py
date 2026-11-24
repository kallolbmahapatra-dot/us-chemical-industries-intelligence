"""UI-05 regression tests: application state and service reliability.

Each test reproduces a defect from the independent UI reviews with synthetic fakes (no network): composer and Retry
gating when status is unknown or chat is unavailable, history reopen replacing the open conversation, stale
sources after an envelope-less run, unexpected exceptions on the analysis pages, session expiry versus transient
failures, and errors that made the selection look cleared.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from streamlit.testing.v1 import AppTest

from cii.app_services.bundle import build_services
from cii.contracts.app_views import ServiceMode
from cii.contracts.enums import ChatSessionStatus, ErrorCode, RunStatus
from cii.contracts.errors import CIIError, ModelError, ToolInputError
from cii.contracts.ids import issuer_id_for
from tests.conftest import REPO_ROOT
from tests.e2e.test_answer_rendering import envelope, texts
from tests.e2e.test_service_degradation import Wrap, _raise

MAIN = str(REPO_ROOT / "app" / "main.py")
MERIDIAN = issuer_id_for("0099000101")  # research-ready demo issuer
AURORA = issuer_id_for("0099000102")


def _app(bundle=None) -> AppTest:
    at = AppTest.from_file(MAIN, default_timeout=60)
    if bundle is not None:
        at.session_state["cii.services"] = bundle
    at.run()
    assert not at.exception, at.exception
    return at


def _composer(at: AppTest):
    return at.chat_input(key="cii-composer").proto


def _retry_buttons(at: AppTest) -> list:
    return [b for b in at.button if b.label == "Retry"]


class Sequence:
    """Research service whose `ask` returns or raises the given outcomes in order (sessions from the demo)."""

    def __init__(self, inner, *outcomes) -> None:
        self._inner, self._outcomes = inner, list(outcomes)

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def ask(self, session_id, text):
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


# ------------------------------------------------------------------------------- composer gating
def test_composer_is_paused_when_the_status_service_fails(no_network):
    base = build_services()
    at = _app(replace(base, status=Wrap(base.status, system_status=_raise(RuntimeError("status down")))))
    at.segmented_control(key="cii-ctx-scope").set_value("catalogue").run()
    composer = _composer(at)
    assert composer.disabled  # used to be enabled: a failed check was treated like "not reported"
    assert "could not be checked" in composer.placeholder
    assert all(b.disabled for b in at.button if b.key and b.key.startswith("cii-sugg-btn-"))
    assert "System status could not be retrieved" in texts(at)
    assert "status down" not in texts(at)


def test_composer_without_a_status_service_follows_the_scope_only(no_network):
    at = _app(replace(build_services(), status=None))  # F §2.10 alone: no status extension, nothing to gate on
    at.segmented_control(key="cii-ctx-scope").set_value("catalogue").run()
    assert not _composer(at).disabled
    assert "System status is not reported by this service." in texts(at)


def test_pending_question_is_not_run_while_chat_is_unavailable(no_network):
    base = build_services()
    at = _app(base)
    at.segmented_control(key="cii-ctx-scope").set_value("catalogue").run()
    base.demo_scenario.model_endpoint_down = True
    at.session_state["cii.pending_question"] = "What can CII do?"  # e.g. a Retry clicked just before the outage
    at.run()
    assert not at.exception, at.exception
    assert at.session_state["cii.turns"] == []
    assert at.session_state["cii.pending_question"] is None
    assert "was not sent" in texts(at)


# ------------------------------------------------------------------------------- Retry gating
def _failed_turn_app(**changes) -> AppTest:
    base = build_services()
    bundle = replace(base, research=Sequence(base.research, envelope(RunStatus.FAILED)), research_stream=None)
    at = _app(replace(bundle, **changes))
    at.segmented_control(key="cii-ctx-scope").set_value("catalogue").run()
    at.chat_input(key="cii-composer").set_value("A question").run()
    assert [b.disabled for b in _retry_buttons(at)] == [False]
    return at


def test_retry_is_disabled_while_research_chat_is_unavailable(no_network):
    at = _failed_turn_app()
    at.session_state["cii.services"].demo_scenario.model_endpoint_down = True
    at.run()
    retry = _retry_buttons(at)
    assert [b.disabled for b in retry] == [True]  # used to stay clickable and start a run behind the gate
    assert "Retry is unavailable" in texts(at)


def test_retry_is_disabled_when_the_scope_has_no_research_ready_company(no_network):
    at = _failed_turn_app()
    at.segmented_control(key="cii-ctx-scope").set_value("companies").run()
    assert [b.disabled for b in _retry_buttons(at)] == [True]


def test_retry_runs_again_when_chat_is_available(no_network):
    at = _failed_turn_app()
    at.session_state["cii.services"].research._outcomes.append(envelope(RunStatus.COMPLETED))
    _retry_buttons(at)[0].click().run()
    assert not at.exception, at.exception
    assert [t.envelope.status for t in at.session_state["cii.turns"]] == [RunStatus.FAILED, RunStatus.COMPLETED]


# ------------------------------------------------------------------------------- stale sources
def test_envelope_less_latest_run_does_not_show_an_older_answers_sources(no_network):
    base = build_services()
    research = Sequence(base.research, envelope(RunStatus.COMPLETED), RuntimeError("worker crashed"))
    at = _app(replace(base, research=research, research_stream=None))
    at.segmented_control(key="cii-ctx-scope").set_value("catalogue").run()
    at.chat_input(key="cii-composer").set_value("First question").run()
    assert "Filings cited in the latest answer" in texts(at)
    at.chat_input(key="cii-composer").set_value("Second question").run()
    assert not at.exception, at.exception
    text = texts(at)
    assert "Filings cited in the latest answer" not in text  # used to show the first answer's filings
    assert "The latest question returned no cited filings." in text


# ------------------------------------------------------------------------------- history reopen
def _two_questions_then_history() -> AppTest:
    at = _app()
    at.segmented_control(key="cii-ctx-scope").set_value("catalogue").run()
    at.chat_input(key="cii-composer").set_value("What can CII do?").run()
    at.chat_input(key="cii-composer").set_value("Which companies are research-ready?").run()
    assert len(at.session_state["cii.turns"]) == 2
    at.switch_page("pages/7_history.py").run()
    return at


def test_history_reopen_asks_before_replacing_the_open_conversation(no_network):
    at = _two_questions_then_history()
    open_turns = [t.turn_id for t in at.session_state["cii.turns"]]
    at.button(key="hist-open-1").click().run()
    assert not at.exception, at.exception
    assert [t.turn_id for t in at.session_state["cii.turns"]] == open_turns  # nothing replaced yet
    assert "2 questions are open in the research chat" in texts(at)
    at.button(key="hist-cancel-1").click().run()
    assert [t.turn_id for t in at.session_state["cii.turns"]] == open_turns
    assert not any(b.key == "hist-replace-1" for b in at.button)


def test_history_reopen_replaces_only_after_confirmation(no_network):
    at = _two_questions_then_history()
    at.button(key="hist-open-1").click().run()
    at.button(key="hist-replace-1").click().run()
    assert not at.exception, at.exception
    turns = at.session_state["cii.turns"]
    assert len(turns) == 1 and turns[0].restored and turns[0].question == "What can CII do?"


def test_history_reopen_without_an_open_conversation_needs_no_confirmation(no_network):
    at = _two_questions_then_history()
    at.session_state["cii.turns"] = []
    at.run()
    at.button(key="hist-open-0").click().run()
    turns = at.session_state["cii.turns"]
    assert len(turns) == 1 and turns[0].restored


# ------------------------------------------------------------------------------- analysis pages
def _fin_app(**changes) -> AppTest:
    base = build_services()
    at = _app(replace(base, **changes))
    at.multiselect(key="cii-ctx-picker").set_value([MERIDIAN, AURORA]).run()
    return at


def test_unexpected_calculation_error_keeps_the_page_and_other_results(no_network):
    base = build_services()
    calls = {"n": 0}

    def calculate(req):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("engine crashed")
        return base.finance.calculate(req)

    at = _fin_app(finance=Wrap(base.finance, calculate=calculate))
    at.switch_page("pages/4_financials.py").run()
    at.button(key="fin-run").click().run()
    assert not at.exception, at.exception  # used to replace the page with Streamlit's error
    text = texts(at)
    assert "failed unexpectedly" in text and "Reference" in text and "engine crashed" not in text
    assert len(at.session_state["cii.fin_results"]) == calls["n"] - 1


def test_calculation_cii_error_shows_message_and_code(no_network):
    base = build_services()
    err = CIIError(ErrorCode.FACTS_NOT_AVAILABLE, "Facts are not available for this issuer.")
    at = _fin_app(finance=Wrap(base.finance, calculate=_raise(err)))
    at.switch_page("pages/4_financials.py").run()
    at.button(key="fin-run").click().run()
    text = texts(at)
    assert "Facts are not available for this issuer." in text and "FACTS_NOT_AVAILABLE" in text


def test_unexpected_comparison_error_is_reported_and_clears_the_old_result(no_network):
    base = build_services()
    finance = Wrap(base.finance)
    at = _fin_app(finance=finance)
    at.switch_page("pages/6_comparison.py").run()
    at.button(key="cmp-run").click().run()
    assert at.session_state["cii.cmp_result"] is not None
    finance._overrides["compare"] = _raise(RuntimeError("compare crashed"))
    at.button(key="cmp-run").click().run()
    assert not at.exception, at.exception
    text = texts(at)
    assert "failed unexpectedly" in text and "Reference" in text and "compare crashed" not in text
    assert at.session_state["cii.cmp_result"] is None


def test_unexpected_registry_error_on_sources_is_reported(no_network):
    base = build_services()
    at = _app(replace(base, lineage=Wrap(base.lineage, list_filings=_raise(RuntimeError("registry crashed")))))
    at.switch_page("pages/5_sources.py").run()
    assert not at.exception, at.exception
    text = texts(at)
    assert "The filing registry is unavailable." in text and "Reference" in text


# ------------------------------------------------------------------------------- session expiry vs failure
def _selected_app():
    base = build_services()
    history = Wrap(base.research_history)
    at = _app(replace(base, research_history=history))
    at.multiselect(key="cii-ctx-picker").set_value([MERIDIAN]).run()
    return at, base, history


@pytest.mark.parametrize(
    "error",
    [RuntimeError("connection reset"), ModelError(ErrorCode.TOOL_TIMEOUT, "Session store timed out.", retryable=True)],
    ids=["unexpected", "retryable"],
)
def test_transient_session_failure_keeps_the_session_and_selection(no_network, error):
    at, _, history = _selected_app()
    sid = at.session_state["cii.session_id"]
    history._overrides["get_session"] = _raise(error)
    at.run()
    at.run()
    assert not at.exception, at.exception
    assert at.session_state["cii.session_id"] == sid  # used to open a new session and clear the selection
    assert at.multiselect(key="cii-ctx-picker").value == [MERIDIAN]
    text = texts(at)
    assert "could not be refreshed" in text and "no longer available" not in text


def test_session_reported_expired_by_the_service_is_replaced_and_announced(no_network):
    at, base, history = _selected_app()
    sid = at.session_state["cii.session_id"]

    def get_session(session_id):
        state = base.research_history.get_session(session_id)
        return state.model_copy(update={"status": ChatSessionStatus.EXPIRED}) if session_id == sid else state

    history._overrides["get_session"] = get_session
    at.run()
    at.run()
    assert not at.exception, at.exception
    assert at.session_state["cii.session_id"] != sid  # an expired session used to be kept and reused
    assert "no longer available, so a new one was started" in texts(at)


def test_session_rejected_by_the_service_is_replaced_and_announced(no_network):
    at, base, history = _selected_app()
    sid = at.session_state["cii.session_id"]

    def get_session(session_id):
        if session_id == sid:
            raise ToolInputError(ErrorCode.INPUT_INVALID_ISSUER, "This research session has expired.")
        return base.research_history.get_session(session_id)

    history._overrides["get_session"] = get_session
    at.run()
    at.run()
    assert at.session_state["cii.session_id"] != sid
    assert "company selection and filing filters were cleared" in texts(at)


# ------------------------------------------------------------------------------- selection under errors
def test_catalogue_failure_does_not_present_the_selection_as_empty(no_network):
    base = build_services()
    catalogue = Wrap(base.catalogue)
    at = _app(replace(base, catalogue=catalogue))
    at.multiselect(key="cii-ctx-picker").set_value([MERIDIAN, AURORA]).run()
    at.session_state["cii.catalogue_index"] = None  # the next load fails
    catalogue._overrides["search"] = _raise(RuntimeError("catalogue down"))
    at.run()
    assert not at.exception, at.exception
    text = texts(at)
    assert "None selected" not in text and "No company selected" not in text
    assert "2 selected companies cannot be shown because the company catalogue is unavailable" in text
    assert list(at.session_state["cii.session_state"].selected_issuer_ids) == [MERIDIAN, AURORA]
    composer = _composer(at)
    assert composer.disabled and "catalogue is unavailable" in composer.placeholder


def test_live_mode_status_failure_is_also_explained_on_settings(no_network):
    base = build_services()
    bundle = replace(base, mode=ServiceMode.LIVE, status=Wrap(base.status, system_status=_raise(RuntimeError("x"))))
    at = _app(bundle)
    at.switch_page("pages/8_settings.py").run()
    assert not at.exception, at.exception
    text = texts(at)
    assert "System status could not be retrieved" in text and "Reference" in text
    assert "not reported by the configured services" not in text
