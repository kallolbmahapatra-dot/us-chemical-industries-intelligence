"""UI resilience: failing services degrade one panel instead of crashing the page (F §6 rule 5), and the UI
works with only the normative F §2.10 services (every proposed extension absent)."""

from __future__ import annotations

from dataclasses import replace

import pytest
from streamlit.testing.v1 import AppTest

from cii.app_services.bundle import build_services
from cii.contracts.enums import ErrorCode
from cii.contracts.errors import CIIError, ModelError
from cii.contracts.ids import issuer_id_for
from tests.conftest import REPO_ROOT

MAIN = str(REPO_ROOT / "app" / "main.py")
MERIDIAN = issuer_id_for("0099000101")


def _app(bundle) -> AppTest:
    at = AppTest.from_file(MAIN, default_timeout=60)
    at.session_state["cii.services"] = bundle
    at.run()
    assert not at.exception, at.exception
    return at


def _texts(at) -> str:
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption] + [e.value for e in at.error]
    return " ".join(parts)


class _Raising:
    """Wraps a service; the named methods raise the given CIIError."""

    def __init__(self, inner, error: CIIError, *methods: str) -> None:
        self._inner, self._error, self._methods = inner, error, set(methods)

    def __getattr__(self, name):
        if name in self._methods:

            def boom(*_a, **_k):
                raise self._error

            return boom
        return getattr(self._inner, name)


class _FailingStream:
    def __init__(self, error: Exception) -> None:
        self._error = error

    def ask_stream(self, session_id, text):
        raise self._error
        yield  # pragma: no cover - makes this a generator


@pytest.mark.parametrize(
    "error",
    [ModelError(ErrorCode.LLM_TIMEOUT, "The model endpoint timed out.", retryable=True), RuntimeError("boom")],
    ids=["cii-error", "unexpected-error"],
)
def test_failing_research_stream_shows_message_not_crash(no_network, error):
    at = _app(replace(build_services(), research_stream=_FailingStream(error)))
    at.segmented_control(key="cii-ctx-scope").set_value("catalogue").run()
    at.chat_input(key="cii-composer").set_value("Which companies are research-ready?").run()
    assert not at.exception, at.exception
    text = _texts(at)
    assert "The research run did not complete" in text
    expected = "The model endpoint timed out." if isinstance(error, CIIError) else "failed unexpectedly"
    assert expected in text
    assert "boom" not in text  # internal exception text is never shown
    assert any(b.label == "Retry" for b in at.button)


def test_failing_issuer_profile_shows_message(no_network):
    base = build_services()
    err = CIIError(ErrorCode.TOOL_FAILED, "Catalogue temporarily unavailable.")
    at = _app(replace(base, catalogue=_Raising(base.catalogue, err, "profile")))
    at.session_state["cii.issuer_detail"] = MERIDIAN
    at.switch_page("pages/2_issuer.py").run()
    assert not at.exception, at.exception
    assert "Catalogue temporarily unavailable." in _texts(at)


def test_failing_catalogue_search_keeps_pages_usable(no_network):
    base = build_services()
    err = CIIError(ErrorCode.TOOL_FAILED, "Catalogue temporarily unavailable.")
    at = _app(replace(base, catalogue=_Raising(base.catalogue, err, "search")))
    assert "Catalogue temporarily unavailable." in _texts(at)  # research page: inspector cannot list companies
    at.switch_page("pages/1_catalogue.py").run()
    assert not at.exception, at.exception
    assert "Catalogue temporarily unavailable." in _texts(at)


def test_failing_lineage_and_history_show_messages(no_network):
    base = build_services()
    err = CIIError(ErrorCode.TOOL_FAILED, "Registry temporarily unavailable.")
    bundle = replace(
        base,
        lineage=_Raising(base.lineage, err, "list_filings"),
        research_history=_Raising(base.research_history, err, "history"),
    )
    at = _app(bundle)
    at.switch_page("pages/5_sources.py").run()
    assert not at.exception, at.exception
    assert "Registry temporarily unavailable." in _texts(at)
    at.switch_page("pages/7_history.py").run()
    assert not at.exception, at.exception
    assert "Registry temporarily unavailable." in _texts(at)


def test_failing_comparison_clears_previous_result(no_network):
    at = _app(build_services())
    picker = at.multiselect(key="cii-ctx-picker")
    picker.set_value([issuer_id_for("0099000101"), issuer_id_for("0099000102")]).run()
    at.switch_page("pages/6_comparison.py").run()
    at.button(key="cmp-run").click().run()
    assert "Side by side" in _texts(at) or "SIDE BY SIDE" in _texts(at).upper()
    bundle = at.session_state["cii.services"]
    err = CIIError(ErrorCode.TOOL_FAILED, "Comparison service unavailable.")
    at.session_state["cii.services"] = replace(bundle, finance=_Raising(bundle.finance, err, "compare"))
    at.button(key="cmp-run").click().run()
    assert not at.exception, at.exception
    text = _texts(at)
    assert "Comparison service unavailable." in text
    assert "Side by side" not in text  # the earlier result is not left on screen as if current


def test_ui_works_with_only_normative_services(no_network):
    """All proposed extensions (P-UI-01..05) absent: the session must persist and research still answers."""
    bundle = replace(
        build_services(), research_stream=None, research_history=None, metrics=None, lineage=None, status=None
    )
    at = _app(bundle)
    at.multiselect(key="cii-ctx-picker").set_value([MERIDIAN]).run()
    at.run()  # an extra rerun must not open a new session and lose the selection
    assert at.multiselect(key="cii-ctx-picker").value == [MERIDIAN]
    at.chat_input(key="cii-composer").set_value("What raw-material and energy-cost risks are identified?").run()
    assert not at.exception, at.exception
    text = _texts(at)
    assert "did not report stage-level progress" in text
    assert "Sources · " in text
    for page in ("pages/5_sources.py", "pages/7_history.py", "pages/4_financials.py", "pages/8_settings.py"):
        at.switch_page(page).run()
        assert not at.exception, (page, at.exception)
