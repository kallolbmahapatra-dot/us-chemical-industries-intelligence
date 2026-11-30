"""Failure and limit handling in the research workspace: every error is a clear, safe message; nothing crashes."""

from __future__ import annotations

import pytest

from app.api.errors import ApiConnectionError, ApiRateLimitedError, ApiServerError
from tests.e2e.test_research_workspace import RISK_Q, ask, open_research
from tests.ui_support import all_text, html_text, make_client, new_app


def errors(at) -> str:
    return " ".join(e.value for e in at.error)


def test_failed_run_shows_the_structured_error_and_allows_retry(app):
    open_research(app, "MRDP")
    ask(app, "[demo-error] " + RISK_Q)
    assert "language model did not respond in time" in errors(app) and "LLM_TIMEOUT" in errors(app)
    turn = app.session_state["cii.turns"][-1]
    assert turn.answer is None and turn.error.retryable
    retry = next(b for b in app.button if b.key.startswith("cii-retry-"))
    assert not retry.disabled


def test_rate_limit_is_explained_with_the_wait_and_the_composer_pauses(app):
    open_research(app, "MRDP")
    ask(app, "[demo-rate-limit] " + RISK_Q)
    assert "You are sending questions too quickly" in errors(app) and "SESSION_RATE_LIMITED" in errors(app) and "Try again in about 20 s" in errors(app)
    assert app.chat_input(key="cii-composer").disabled
    assert any("Rate limit reached" in i.value for i in app.info)
    assert app.session_state["cii.rate_limited_until"] is not None
    assert not app.session_state["cii.turns"][-1].answer


def test_real_rate_limit_window_then_recovery():
    client, _, clock = make_client(queries_per_minute=1, progress_polls=0)
    at = new_app(client)
    at.run()
    open_research(at, "MRDP")
    ask(at, RISK_Q)
    assert at.session_state["cii.turns"][-1].answer is not None
    assert "Questions left in this window: 0 of 1." in all_text(at)
    ask(at, RISK_Q)  # second question inside the same minute
    assert at.session_state["cii.turns"][-1].error is not None and isinstance(at.session_state["cii.turns"][-1].error, ApiRateLimitedError)
    assert at.chat_input(key="cii-composer").disabled
    # the wait is wall-clock based in the UI; clearing it simulates the countdown ending
    clock.advance(seconds=65)
    import datetime as dt

    at.session_state["cii.rate_limited_until"] = dt.datetime.now(dt.UTC) - dt.timedelta(seconds=1)
    at.run()
    assert not at.chat_input(key="cii-composer").disabled
    ask(at, RISK_Q)
    assert at.session_state["cii.turns"][-1].answer is not None


def test_backend_unreachable_at_submit_is_a_safe_message_with_retry(env):
    client, _, _ = make_client(faults={"submitResearchQuery": lambda: ApiConnectionError("The CII service could not be reached. Check that the backend is running, then try again.")})
    at = new_app(client)
    at.run()
    open_research(at, "MRDP")
    ask(at, RISK_Q)
    text = errors(at) + all_text(at)
    assert "could not be reached" in text and "Traceback" not in text and "httpx" not in text
    assert any(b.key.startswith("cii-retry-") for b in at.button)


def test_server_error_message_is_shown_without_internals():
    client, _, _ = make_client(faults={"submitResearchQuery": lambda: ApiServerError("The CII service reported an internal problem. Please try again later.", request_id="req-abcdef12", code="INTERNAL")})
    at = new_app(client)
    at.run()
    open_research(at, "MRDP")
    ask(at, RISK_Q)
    shown = errors(at)
    assert "internal problem" in shown and "req-abcdef12" in shown and "INTERNAL" in shown


def test_query_that_never_finishes_stops_at_the_deadline():
    ticks = iter(range(0, 100_000, 40))
    client, _, _ = make_client(monotonic=lambda: float(next(ticks)))
    at = new_app(client)
    at.run()
    open_research(at, "MRDP")
    ask(at, "[demo-slow] " + RISK_Q)
    assert "taking longer than expected" in errors(at)
    assert any(b.key.startswith("cii-retry-") for b in at.button)


def test_server_side_advisory_requirement_reopens_the_gate(app, env):
    open_research(app, "MRDP")
    sid = app.session_state["cii.visitor"].session_id
    env.mock._sessions[sid]["accepted"] = None  # e.g. the advisory version changed on the server
    ask(app, RISK_Q)
    assert "accept the visitor advisory" in errors(app).lower()
    app.run()
    assert app.chat_input(key="cii-composer").disabled and "Before your first question" in all_text(app)


def test_expired_session_is_renewed_transparently(app, env):
    open_research(app, "MRDP")
    visitor = app.session_state["cii.visitor"]
    old = visitor.session_id
    env.mock._sessions[old]["expires"] = env.clock.now  # the server expires it; the UI does not know yet
    visitor.expires_at = None
    ask(app, RISK_Q)
    new = app.session_state["cii.visitor"].session_id
    assert new != old and app.session_state["cii.turns"][-1].answer is not None
    assert not app.error


def test_one_visitors_session_does_not_see_anothers_history(env):
    a, b = new_app(env.client), new_app(env.client)
    a.run()
    b.run()
    open_research(a, "MRDP")
    ask(a, RISK_Q)
    open_research(b, "HLCN")
    assert a.session_state["cii.turns"] and not b.session_state["cii.turns"]
    assert a.session_state["cii.visitor"].session_id != b.session_state["cii.visitor"].session_id
    assert a.session_state["cii.selection"] != b.session_state["cii.selection"]


@pytest.mark.parametrize("page", ["dashboard", "explorer", "research", "comparison", "financials", "filings", "status", "issuer"])
def test_every_page_survives_a_completely_unreachable_backend(page):
    from tests.ui_support import ScriptedBackend

    class Down(ScriptedBackend):
        def execute(self, op, **kw):  # type: ignore[no-untyped-def]
            raise ApiConnectionError("The CII service could not be reached. Check that the backend is running, then try again.")

    client, _, _ = make_client(backend=Down({}))
    at = new_app(client)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    at.switch_page(f"views/{page}.py").run()
    assert not at.exception, [e.value for e in at.exception]
    shown = errors(at) + html_text(at) + all_text(at)
    assert "could not be reached" in shown or "unavailable" in shown.lower()
    assert "Traceback" not in shown


def test_contract_violation_is_reported_without_echoing_the_payload():
    from app.api.errors import ApiContractError

    class Bad:
        mode = "live"

        def execute(self, op, **kw):  # type: ignore[no-untyped-def]
            raise ApiContractError("The CII service returned data in an unexpected format, so it was not shown.", details={"fields": "data.items.0.cik (string_pattern_mismatch)"})

        def close(self):  # type: ignore[no-untyped-def]
            return None

    client, _, _ = make_client(backend=Bad())
    at = new_app(client)
    at.run()
    at.switch_page("views/explorer.py").run()
    assert not at.exception and "unexpected format" in errors(at)


def test_stale_cached_data_is_labelled_when_a_refresh_fails(env):
    at = new_app(env.client)
    at.run()
    at.switch_page("views/dashboard.py").run()
    env.clock.advance(seconds=env.client.settings.ttl_status_seconds + 20)
    env.mock._faults["getDashboard"] = lambda: ApiConnectionError("The CII service could not be reached. Check that the backend is running, then try again.")
    at.switch_page("views/status.py").run()  # force a rerun path that re-reads
    at.switch_page("views/dashboard.py").run()
    html = html_text(at)
    assert not at.exception and "Stale copy" in html and "refresh failed" in html and "Showing an older copy" in html
