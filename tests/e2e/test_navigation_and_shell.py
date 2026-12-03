"""Every page renders in mock mode, with provenance, the disclaimer and the global selection panel.

The assistant (chat) is the landing page; the other pages are the data behind it."""

from __future__ import annotations

import pytest

from tests.ui_support import accept_advisory, all_text, goto

PAGES = {
    "dashboard": "Research dashboard",
    "research": "CII Assistant",
    "explorer": "Issuer explorer",
    "issuer": "Issuer detail",
    "comparison": "Company comparison",
    "financials": "Financial analysis",
    "filings": "Filings & evidence",
    "status": "System & data status",
    "traces": "Trace dashboard",
    "advisory": "Visitor advisory",
}


def test_entry_point_opens_the_assistant(app):
    # ADR-0017 D-01: the product is a public chatbot. A visitor lands on the chat, with the composer on the page.
    assert [t.value for t in app.title] == ["CII Assistant"]
    assert app.chat_input(key="cii-composer") is not None
    assert "What would you like to know?" in " ".join(str(h.value) for h in app.get("html"))


def test_new_chat_in_the_sidebar_clears_the_conversation_and_returns_to_the_assistant(app):
    accept_advisory(app)
    app.chat_input(key="cii-composer").set_value("What raw-material and energy-cost risks are identified?").run()
    assert len(app.session_state["cii.turns"]) == 1
    goto(app, "dashboard")
    app.sidebar.button(key="cii-new-chat").click().run()
    assert not app.exception
    assert [t.value for t in app.title] == ["CII Assistant"] and app.session_state["cii.turns"] == []
    # AppTest tracks the page it was last told to open, not the one the script switched to; a browser follows the
    # switch by itself. Point the harness at the assistant before typing.
    goto(app, "research")
    app.chat_input(key="cii-composer").set_value("Summarise material legal proceedings.").run()
    turns = app.session_state["cii.turns"]
    assert len(turns) == 1 and turns[0].question == "Summarise material legal proceedings."
    assert turns[0].request.conversation_id is None  # questions are independent (contract 1.2.0)


@pytest.mark.parametrize(("page", "title"), PAGES.items())
def test_every_page_renders_with_title_provenance_and_disclaimer(app, page, title):
    goto(app, page)
    assert [t.value for t in app.title] == [title]
    text = all_text(app)
    sidebar = " ".join(str(h.value) for h in app.sidebar.get("html"))
    assert "Demo mode" in sidebar  # the data mode is visible on every page, loaded data or not
    if page != "issuer":  # the issuer page shows provenance once an issuer is chosen (tested separately)
        assert "Demo fixture" in text and "Synthetic demonstration data" in text
    assert "Factual analysis of SEC filings. Not investment advice." in text


def test_sidebar_shows_the_global_selection_panel_on_every_page(app):
    for page in PAGES:
        goto(app, page)
        assert "Selected companies" in " ".join(m.value for m in app.sidebar.markdown)


def test_pages_register_every_documented_view():
    from tests.ui_support import REPO_ROOT

    registered = (REPO_ROOT / "app" / "main.py").read_text(encoding="utf-8")
    for page in PAGES:
        assert f'url_path="{page}"' in registered and (REPO_ROOT / "app" / "views" / f"{page}.py").exists()


def test_no_exception_after_visiting_all_pages_in_one_session(app):
    for page in PAGES:
        goto(app, page)
    goto(app, "dashboard")
