"""UI-03 regression tests: service errors and missing capabilities degrade safely without misleading users
(UI contract gap register UI-DEF-04, UI-DEF-07, UI-DEF-14, UI-DEF-17 and related findings)."""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from streamlit.testing.v1 import AppTest

from cii.app_services.bundle import build_services
from cii.contracts.app_views import JobRef
from cii.contracts.enums import ErrorCode, JobStatus, JobType, RunStatus
from cii.contracts.errors import CIIError, ModelError, ToolInputError
from cii.contracts.ids import issuer_id_for
from tests.conftest import REPO_ROOT
from tests.e2e.test_answer_rendering import CLARIFY, REFUSAL, ask, envelope, texts

MAIN = str(REPO_ROOT / "app" / "main.py")
MERIDIAN = issuer_id_for("0099000101")


def _app(bundle=None) -> AppTest:
    at = AppTest.from_file(MAIN, default_timeout=60)
    if bundle is not None:
        at.session_state["cii.services"] = bundle
    at.run()
    assert not at.exception, at.exception
    return at


def _all_text(at: AppTest) -> str:
    return texts(at) + "\n" + "\n".join(s.value for s in at.success)


class Wrap:
    """Delegates to a service; `overrides` replace individual methods."""

    def __init__(self, inner, **overrides) -> None:
        self._inner, self._overrides = inner, overrides

    def __getattr__(self, name):
        return self._overrides.get(name) or getattr(self._inner, name)


def _raise(exc: BaseException):
    def boom(*_a, **_k):
        raise exc

    return boom


# ------------------------------------------------------------------------------- UI-DEF-17 retry gating
@pytest.mark.parametrize(
    ("status", "kw", "retry"),
    [
        (RunStatus.COMPLETED, {}, False),
        (RunStatus.ABSTAINED, {}, False),
        (RunStatus.REFUSED, {"md": None, "refusal": REFUSAL}, False),
        (RunStatus.NEEDS_CLARIFICATION, {"md": None, "refusal": CLARIFY}, False),
        (RunStatus.BUDGET_EXHAUSTED, {}, False),
        (RunStatus.FAILED, {}, True),
        (RunStatus.TIMED_OUT, {}, True),
    ],
)
def test_retry_offered_only_for_failures_and_time_outs(no_network, status, kw, retry):
    at = ask(envelope(status, **kw))
    assert any(b.label == "Retry" for b in at.button) is retry


@pytest.mark.parametrize("retryable", [True, False])
def test_retry_follows_the_raised_errors_retryable_flag(no_network, retryable):
    base = build_services()
    err = ModelError(ErrorCode.LLM_TIMEOUT, "The model endpoint timed out.", retryable=retryable)
    at = _app(replace(base, research=Wrap(base.research, ask=_raise(err)), research_stream=None))
    at.segmented_control(key="cii-ctx-scope").set_value("catalogue").run()
    at.chat_input(key="cii-composer").set_value("Which companies are research-ready?").run()
    assert not at.exception, at.exception
    text = texts(at)
    assert "The model endpoint timed out." in text and "LLM_TIMEOUT" in text
    assert any(b.label == "Retry" for b in at.button) is retryable
    assert ("Use Retry" in text) is retryable


# ------------------------------------------------------------------------------- UI-DEF-07 unexpected errors
def test_unexpected_error_shows_reference_and_keeps_details_out_of_page_and_log(no_network, caplog):
    base = build_services()
    detail = "internal detail with user text"
    bundle = replace(base, catalogue=Wrap(base.catalogue, search=_raise(RuntimeError(detail))))
    with caplog.at_level(logging.WARNING, logger="cii.ui"):
        at = _app(bundle)
        at.switch_page("pages/1_catalogue.py").run()
    assert not at.exception, at.exception  # used to replace the page with Streamlit's generic error
    text = texts(at)
    assert "The company catalogue is unavailable." in text and "Reference" in text
    assert detail not in text
    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert "RuntimeError" in logged and "[ref " in logged
    assert detail not in logged  # the exception message (which may contain user input) is not logged


def test_cii_error_shows_user_message_and_code(no_network):
    base = build_services()
    err = CIIError(ErrorCode.TOOL_FAILED, "Catalogue temporarily unavailable.")
    at = _app(replace(base, catalogue=Wrap(base.catalogue, search=_raise(err))))
    text = texts(at)
    assert "Catalogue temporarily unavailable." in text and "TOOL_FAILED" in text


def test_unexpected_error_from_selection_update_is_reported_not_raised(no_network):
    base = build_services()
    bundle = replace(base, research=Wrap(base.research, update_selection=_raise(RuntimeError("db down"))))
    at = _app(bundle)
    at.multiselect(key="cii-ctx-picker").set_value([MERIDIAN]).run()
    assert not at.exception, at.exception
    text = texts(at)
    assert "failed unexpectedly" in text and "Reference" in text and "db down" not in text


def test_expired_research_session_is_announced(no_network):
    base = build_services()
    history = Wrap(base.research_history)
    at = _app(replace(base, research_history=history))
    at.multiselect(key="cii-ctx-picker").set_value([MERIDIAN]).run()
    old_session = at.session_state["cii.session_id"]

    def get_session(session_id):  # the old session expired service-side; new sessions work
        if session_id == old_session:
            raise ToolInputError(ErrorCode.INPUT_INVALID_ISSUER, "This research session has expired.")
        return base.research_history.get_session(session_id)

    history._overrides["get_session"] = get_session
    at.run()
    at.run()  # the notice is shown on the run after the new session was opened (flash)
    assert not at.exception, at.exception
    assert at.multiselect(key="cii-ctx-picker").value == []
    text = texts(at)
    assert "no longer available, so a new one was started" in text
    assert "company selection and filing filters were cleared" in text


def test_history_reopen_failure_is_explained_and_stays_on_history(no_network):
    base = build_services()
    err = CIIError(ErrorCode.TOOL_FAILED, "Stored answer unavailable.")
    at = _app(replace(base, research_history=Wrap(base.research_history, answer=_raise(err))))
    at.segmented_control(key="cii-ctx-scope").set_value("catalogue").run()
    at.chat_input(key="cii-composer").set_value("What can CII do?").run()
    at.switch_page("pages/7_history.py").run()
    open_turns = [t.turn_id for t in at.session_state["cii.turns"]]
    at.button(key="hist-open-0").click().run()
    at.button(key="hist-replace-0").click().run()  # UI-05: confirm replacing the open conversation
    assert not at.exception, at.exception
    text = texts(at)
    assert "Stored answer unavailable." in text and "could not be reopened" in text
    assert any(b.key == "hist-open-0" for b in at.button)  # still on the history page
    assert [t.turn_id for t in at.session_state["cii.turns"]] == open_turns  # a failed reopen replaces nothing


# ------------------------------------------------------------------------------- UI-DEF-04 accession input
@pytest.mark.parametrize("value", ["abcdefghij-kl-mnopqr", "0099000101-26", "0099000101 26 000003"])
def test_malformed_accession_is_not_applied_and_explained(no_network, caplog, value):
    at = _app()
    at.switch_page("pages/5_sources.py").run()
    with caplog.at_level(logging.DEBUG):
        at.text_input(key="src-acc").set_value(value).run()
    assert not at.exception, at.exception  # a 20-character value used to raise a Pydantic ValidationError
    text = texts(at)
    assert "accession filter is not applied" in text
    assert "Filings · " in text  # the registry still lists filings
    assert value not in "\n".join(r.getMessage() for r in caplog.records)


def test_valid_accession_filters_the_registry(no_network):
    at = _app()
    at.switch_page("pages/5_sources.py").run()
    at.text_input(key="src-acc").set_value("0099000101-26-000003").run()
    assert not at.exception, at.exception
    text = texts(at)
    assert "accession filter is not applied" not in text
    assert "Filings · 1" in text


# ------------------------------------------------------------------------------- UI-DEF-14 refresh outcomes
def _job(status: JobStatus, deduplicated: bool) -> JobRef:
    return JobRef(
        job_id=uuid4(),
        job_type=JobType.AVAILABILITY_REFRESH,
        status=status,
        enqueued_at=datetime(2026, 11, 24, 12, 0, tzinfo=UTC),
        deduplicated=deduplicated,
    )


def _refresh(job_or_error) -> str:
    base = build_services()
    fn = _raise(job_or_error) if isinstance(job_or_error, Exception) else (lambda *_a, **_k: job_or_error)
    at = _app(replace(base, catalogue=Wrap(base.catalogue, request_refresh=fn)))
    at.session_state["cii.issuer_detail"] = MERIDIAN
    at.switch_page("pages/2_issuer.py").run()
    at.button(key="iss-refresh").click().run()
    assert not at.exception, at.exception
    return _all_text(at)


def test_refresh_outcomes_are_distinguished(no_network):
    queued = _refresh(_job(JobStatus.QUEUED, False))
    dedup = _refresh(_job(JobStatus.QUEUED, True))
    running = _refresh(_job(JobStatus.RUNNING, False))
    failed = _refresh(_job(JobStatus.DEAD_LETTER, False))
    assert "Refresh queued" in queued
    assert "already requested" in dedup and "No new job was created" in dedup and "Refresh queued" not in dedup
    assert "already running" in running and "Refresh queued" not in running
    assert "did not run" in failed and "dead letter" in failed
    cooldown = _refresh(CIIError(ErrorCode.TOOL_FAILED, "Refresh is cooling down; try again in 12 minutes."))
    assert "cooling down" in cooldown and "Refresh queued" not in cooldown
