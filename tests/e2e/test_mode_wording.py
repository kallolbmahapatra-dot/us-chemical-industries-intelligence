"""UI-03 / UI-DEF-16: statements that are true only for the demo services are shown only in demo mode, and no
user-facing text cites an undecided architecture decision."""

from __future__ import annotations

import re
from dataclasses import replace

import pytest
from streamlit.testing.v1 import AppTest

from cii.app_services.bundle import build_services
from cii.contracts.app_views import ServiceMode
from tests.conftest import REPO_ROOT

MAIN = str(REPO_ROOT / "app" / "main.py")
PERSISTENCE_CLAIMS = ("memory only", "nothing is persisted", "persisted conversations")
PAGES = [
    "pages/3_research.py",
    "pages/7_history.py",
    "pages/1_catalogue.py",
    "pages/4_financials.py",
    "pages/6_comparison.py",
    "pages/5_sources.py",
    "pages/8_settings.py",
]


class NoDemoNotice:
    """A live status service reports no demo notice (the demo's notice text is itself demo-only)."""

    def __init__(self, inner) -> None:
        self._inner = inner

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def demo_notice(self):
        return None


def _app(mode: ServiceMode) -> AppTest:
    bundle = replace(build_services(), mode=mode)
    if mode == ServiceMode.LIVE:
        bundle = replace(bundle, status=NoDemoNotice(bundle.status))
    at = AppTest.from_file(MAIN, default_timeout=60)
    at.session_state["cii.services"] = bundle
    at.run()
    assert not at.exception, at.exception
    return at


def _texts(at: AppTest) -> str:
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption] + [i.value for i in at.info]
    return "\n".join(parts)


@pytest.mark.parametrize("page", ["pages/7_history.py", "pages/8_settings.py"])
def test_persistence_statements_only_in_demo_mode(no_network, page):
    demo = _app(ServiceMode.DEMO)
    demo.switch_page(page).run()
    assert any(claim in _texts(demo) for claim in PERSISTENCE_CLAIMS)
    live = _app(ServiceMode.LIVE)  # retention is a property of the live services (D-24/D-28 open)
    live.switch_page(page).run()
    assert not live.exception, live.exception
    assert not any(claim in _texts(live) for claim in PERSISTENCE_CLAIMS)


def test_no_user_facing_text_cites_an_undecided_decision(no_network):
    at = _app(ServiceMode.DEMO)
    at.segmented_control(key="cii-ctx-scope").set_value("industry").run()
    at.chat_input(key="cii-composer").set_value(
        "Which issuers disclose restructuring or cost-reduction programs?"
    ).run()
    assert "12 of 14 research-ready issuers" in _texts(at)  # the demo's cap is still stated
    for page in PAGES:
        at.switch_page(page).run()
        assert not re.search(r"\bD-\d{2}\b", _texts(at)), page
