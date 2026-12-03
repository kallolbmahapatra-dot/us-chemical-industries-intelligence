"""The assistant (chat): advisory gate, scope, submission, progress, cited answers with inline sources, follow-ups."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from types import SimpleNamespace

from tests.ui_support import accept_advisory, all_text, cik_of, goto, html_text, pick_companies

RISK_Q = "What raw-material and energy-cost risks are identified?"


def _html(at) -> str:
    return html_text(at)


def open_research(app, *tickers, accept=True):
    if tickers:
        goto(app, "explorer")
        pick_companies(app, *tickers)
    goto(app, "research")
    if accept:
        accept_advisory(app)
    return app


def ask(app, question):
    app.chat_input(key="cii-composer").set_value(question).run()
    assert not app.exception, [e.value for e in app.exception]
    return app


# ------------------------------------------------------------------------------------------ gate
def test_composer_is_disabled_until_the_advisory_is_accepted(app):
    open_research(app, "MRDP", accept=False)
    composer = app.chat_input(key="cii-composer")
    assert composer.disabled and composer.proto.placeholder == "Accept the notice above to ask"  # says why, in place
    assert app.button(key="cii-adv-res-accept").disabled  # needs the explicit checkbox first
    app.checkbox(key="cii-adv-res-agree").check().run()
    assert not app.button(key="cii-adv-res-accept").disabled and app.chat_input(key="cii-composer").disabled
    app.button(key="cii-adv-res-accept").click().run()
    assert not app.chat_input(key="cii-composer").disabled


def test_gate_explains_what_is_processed_and_never_claims_zero_data(app):
    open_research(app, "MRDP", accept=False)
    text = all_text(app)
    for needle in ("IIT inference service", "Qdrant Cloud", "Supabase", "Your question text", "Retention is not yet documented", "Draft"):
        assert needle in text or needle in _html(app), needle
    assert "do not enter personal, confidential or sensitive information" in text.lower()
    lowered = text.lower() + _html(app).lower()
    for claim in ("no data is collected", "does not collect", "we do not store", "zero data", "no user data"):
        assert claim not in lowered


def test_acceptance_is_recorded_for_the_current_advisory_version_only(app, env):
    open_research(app, "MRDP")
    sid = app.session_state["cii.visitor"].session_id
    version = env.client.get_advisory().data.version
    assert env.mock._sessions[sid]["accepted"] == version
    # the gate leaves the conversation; the accepted version stays one tap from the full notice
    assert "Before your first question" not in all_text(app)
    assert [p.proto.label for p in app.get("page_link")] == [f"Visitor advisory accepted (version {version})"]


def test_the_gate_keeps_the_warning_processors_and_retention_in_view(app):
    # The chat's gate is compact (it must fit a phone screen with its accept control), but what a visitor agrees to
    # is not hidden: the warning, who processes a question and the retention status are outside the expander.
    open_research(app, accept=False)
    gate = app.chat_message[-1]
    shown = " ".join(str(m.value) for m in gate.markdown if not any(m in e.markdown for e in gate.expander)) + " ".join(str(h.value) for h in gate.get("html"))
    assert "Your question is sent to an external inference service" in shown
    assert "IIT inference service, Qdrant Cloud, Supabase" in shown and "not yet documented" in shown
    assert "Draft" in shown and [e.label for e in gate.expander] == ["What is processed, and by whom"]


def test_advisory_page_shows_the_same_notice(app):
    goto(app, "advisory")
    assert "Before your first question" in all_text(app) or "Before you ask a question" in all_text(app)
    assert not app.exception


# ------------------------------------------------------------------------------------------ scope
def test_a_first_question_needs_no_company_selection(app):
    # A chatbot answers on arrival: with nothing picked, a question covers every research-ready issuer (D-04 order).
    open_research(app)
    assert app.radio(key="cii-res-scope").value == "industry" and not app.chat_input(key="cii-composer").disabled
    assert "All research-ready companies · 12" in _html(app)
    ask(app, RISK_Q)
    req = app.session_state["cii.turns"][0].request
    assert req.scope == "industry" and req.selected_ciks == [] and len(app.session_state["cii.turns"][0].answer.context.effective) == 12


def test_only_my_companies_without_a_selection_disables_the_composer_and_offers_the_way_out(app):
    open_research(app)
    app.radio(key="cii-res-scope").set_value("selected").run()
    composer = app.chat_input(key="cii-composer")
    assert composer.disabled and composer.proto.placeholder == "Pick a company to ask"
    assert "No research-ready company in scope" in _html(app) and "No company in scope" in _html(app)
    app.button(key="cii-res-use-all").click().run()
    assert app.radio(key="cii-res-scope").value == "industry" and not app.chat_input(key="cii-composer").disabled


def test_companies_can_be_picked_without_leaving_the_chat(app):
    open_research(app)
    app.multiselect(key="cii-chat-picker").set_value([cik_of("PNCB"), cik_of("MRDP")]).run()
    assert app.session_state["cii.selection"] == [cik_of("PNCB"), cik_of("MRDP")]
    assert app.radio(key="cii-res-scope").value == "selected"  # picking companies focuses the answers on them
    assert "Pinnacle Cleaning Brands, Meridian Polymer Holdings" in _html(app)
    ask(app, RISK_Q)
    req = app.session_state["cii.turns"][0].request
    assert req.scope == "selected" and req.selected_ciks == [cik_of("PNCB"), cik_of("MRDP")]


def test_removing_every_picked_company_returns_to_all_companies(app):
    open_research(app)
    app.multiselect(key="cii-chat-picker").set_value([cik_of("MRDP")]).run()
    assert app.radio(key="cii-res-scope").value == "selected"
    app.sidebar.button(key=f"cii-remove-{cik_of('MRDP')}").click().run()
    assert app.session_state["cii.selection"] == [] and app.radio(key="cii-res-scope").value == "industry"
    assert not app.chat_input(key="cii-composer").disabled


def test_the_chat_picker_offers_research_ready_issuers_only(app, env):
    open_research(app)
    ready = {i.cik for i in env.client.list_all_issuers() if i.research_ready}
    assert set(app.multiselect(key="cii-chat-picker").options) and len(app.multiselect(key="cii-chat-picker").options) == len(ready)


def test_industry_scope_without_selection_covers_twelve_issuers(app):
    open_research(app)
    app.radio(key="cii-res-scope").set_value("industry").run()
    assert not app.chat_input(key="cii-composer").disabled
    chips = _html(app)
    assert chips.count("1. ") >= 1 and "12. " in chips and "0 selected by you · 12 added by most recent filing · cap 12" in all_text(app)


def test_a_catalogue_larger_than_the_cap_says_that_each_question_picks_its_own_companies(app):
    """More research-ready companies than fit: the preview is the default, the question decides the rest."""
    open_research(app)
    app.radio(key="cii-res-scope").set_value("industry").run()
    ready = len(app.multiselect(key="cii-chat-picker").options)  # the picker offers exactly the research-ready companies
    text = all_text(app)
    assert ready > 12
    assert f"{ready} companies are research-ready." in text
    assert "whose filings match the question best" in text
    # choosing companies yourself needs no such note
    app.radio(key="cii-res-scope").set_value("selected").run()
    assert "whose filings match the question best; the answer" not in all_text(app)


def test_scope_preview_names_issuers_in_selection_order_then_recency(app):
    open_research(app, "PNCB", "MRDP")
    app.radio(key="cii-res-scope").set_value("industry").run()
    html = _html(app)
    assert html.index("1. Pinnacle") < html.index("2. Meridian")
    assert "2 selected by you · 10 added by most recent filing · cap 12" in all_text(app)


def test_selected_but_not_research_ready_issuer_is_called_out(app):
    open_research(app)
    goto(app, "explorer")
    tier_b = next(i.cik for i in app.session_state["cii.client"].list_all_issuers() if i.availability_tier.value == "B" and i.classification.value == "core")
    pick_companies(app, "MRDP")
    app.multiselect(key="cii-picker").set_value([cik_of("MRDP"), tier_b]).run()
    goto(app, "research")
    assert "1 selected issuer(s) are not research-ready and will be left out" in all_text(app)


# ------------------------------------------------------------------------------------------ happy path
def test_typed_question_produces_a_cited_structured_answer(app):
    open_research(app, "MRDP", "HLCN")
    ask(app, RISK_Q)
    html = _html(app)
    assert "Answered" in html or "Partial answer" in html
    assert "cii-block-fact" in html and "Filing fact" in html and "cii-block-interpretation" in html
    assert "Model-generated interpretation" in html and "not a statement from a filing" in html
    assert 'class="cii-cite"' in html
    assert next(m.value for m in app.chat_message[0].markdown).startswith("What raw-material")
    turns = app.session_state["cii.turns"]
    assert len(turns) == 1 and turns[0].answer and turns[0].answer.citations


def test_progress_steps_are_reported_while_the_run_is_in_flight(app):
    open_research(app, "MRDP")
    ask(app, RISK_Q)
    turn = app.session_state["cii.turns"][0]
    assert turn.state.status.value == "completed" and [s.id for s in turn.state.steps] == ["scope", "plan", "retrieve", "calculate", "write", "verify"]
    assert all(s.state == "done" for s in turn.state.steps)


def test_suggested_question_is_submitted_when_clicked(app):
    open_research(app, "MRDP")
    app.button(key="cii-sugg-feedstock_risk").click().run()
    assert len(app.session_state["cii.turns"]) == 1 and "raw-material" in app.session_state["cii.turns"][0].question


def test_starter_questions_appear_once_the_advisory_is_accepted(app):
    # Before acceptance the gate is the only thing to act on (and a first visit fits one screen); no dead buttons.
    open_research(app, "MRDP", accept=False)
    assert not [b for b in app.button if b.key and b.key.startswith("cii-sugg-")]
    accept_advisory(app)
    starters = [b for b in app.button if b.key and b.key.startswith("cii-sugg-")]
    assert len(starters) == 4 and not any(b.disabled for b in starters)


def test_starter_questions_leave_once_the_conversation_starts(app):
    open_research(app, "MRDP")
    ask(app, RISK_Q)
    assert not [b for b in app.button if b.key and b.key.startswith("cii-sugg-")]
    assert "What would you like to know?" not in _html(app)


def test_calculated_values_are_labelled_and_show_inputs_and_formula(app):
    open_research(app, "MRDP", "HLCN")
    ask(app, "Compare gross and operating margins for the latest fiscal year.")
    html = _html(app)
    assert "cii-block-calculation" in html and "Calculated value" in html and "deterministic engine, not the model" in html
    # every engine result once, in one key-metrics table: metric, unit, issuer and period stated
    assert html.count('<table class="cii-table cii-metrics">') == 1 and "Key metrics" in html
    assert '<th scope="row">Gross margin' in html and 'data-label="Unit">%</td>' in html and "cii-col-period" in html
    # the formula and the filed inputs, once per calculation, in a compact expandable detail (no data grid)
    calc = next(e for e in app.expander if e.label.startswith("Gross margin"))
    body = " ".join(str(h.value) for h in calc.get("html"))
    assert "GrossProfit / Revenues" in body and '<th scope="col">Input</th>' in body and "Inputs, exactly as filed" in body
    assert "Calculated by the CII engine from filed values" in body and not calc.dataframe


def test_contradictory_and_missing_evidence_are_stated_not_smoothed_over(app):
    open_research(app, "MRDP")
    ask(app, "Did the outlook on capital spending change between filings?")
    html = _html(app)
    assert "cii-block-contradiction" in html and "Contradictory evidence" in html and "sources disagree" in html
    assert "cii-block-missing_evidence" in html and "No filing in scope gives forward-looking revenue guidance" in html
    assert "Partial answer" in html


def test_every_statement_class_has_its_own_label(app):
    open_research(app, "MRDP", "HLCN", "LMBC", "IWOI", "TDAS")
    ask(app, RISK_Q)
    html = _html(app)
    assert all(label in html for label in ("Filing fact", "Model-generated interpretation", "Missing evidence"))
    assert "Evidence classes in this answer:" in all_text(app)


# ------------------------------------------------------------------------------------------ evidence
def test_evidence_panel_lists_each_citation_with_locator_hash_and_excerpt(app):
    open_research(app, "MRDP", "HLCN")
    ask(app, RISK_Q)
    labels = [e.label for e in app.expander if "10-K" in e.label]
    assert len(labels) == 2 and "Item 1A" in labels[0]
    # sources sit under a heading per company, then per filing (form, period, filing date)
    page = _html(app)
    assert page.count('class="cii-company-name"') == 2 and "Meridian" in page
    assert re.search(r'class="cii-filing">10-K · fiscal year ended \d{4}-\d{2}-\d{2} · filed \d{4}-\d{2}-\d{2}<', page)
    first = next(e for e in app.expander if "10-K" in e.label)
    html = " ".join(h.value for h in first.get("html"))
    assert "Item 1A" in html and "approx." in html and "Artifact SHA-256" in html and "accession" in html.lower()
    assert "Excerpt verified" in html and "<blockquote" in html


def test_demo_citations_have_no_sec_link_and_say_why(app):
    open_research(app, "MRDP")
    ask(app, RISK_Q)
    assert not app.get("link_button")
    assert "SEC link unavailable" in all_text(app)


def test_source_section_can_be_previewed_from_a_citation(app):
    open_research(app, "MRDP")
    ask(app, RISK_Q)
    toggle = next(t for t in app.toggle if t.key.endswith("-section"))
    toggle.set_value(True).run()
    assert "Synthetic demonstration text" in all_text(app) and "Item 1A" in all_text(app)


def test_every_answer_carries_its_own_sources(app):
    # Sources sit under the answer they support (no side panel, no picker), so two answers show two source lists.
    open_research(app, "MRDP")
    ask(app, RISK_Q)
    ask(app, "Compare gross and operating margins for the latest fiscal year.")
    first, second = (m for m in app.chat_message if m.name == "assistant")
    for message, answer in ((first, app.session_state["cii.turns"][0].answer), (second, app.session_state["cii.turns"][1].answer)):
        sources = [e.label.replace("\\", "") for e in message.expander if e.label.replace("\\", "").startswith("[")]
        assert len(sources) == len(answer.citations) >= 1
        assert f"**Sources** · {len(answer.citations)} citation" in " ".join(m.value for m in message.markdown)
    assert any("[E1]" in e.label.replace("\\", "") and "10-K" in e.label for e in first.expander)


def test_a_warning_reported_for_several_issuers_is_shown_once_and_names_them():
    from api_contract.models.common import DataWarning
    from app.domain.answer_view import other_notices

    broadened = "Search filters were widened to find enough evidence."
    missing = "Gross profit is not reported."
    answer = SimpleNamespace(
        warnings=[
            DataWarning(code="FACTS_MISSING", message=missing, cik=cik_of("MRDP")),
            DataWarning(code="EVIDENCE_BROADENED", message=broadened, severity="info"),
            DataWarning(code="FACTS_MISSING", message=missing, cik=cik_of("HLCN")),
            DataWarning(code="FACTS_MISSING", message=missing, cik=cik_of("MRDP")),
        ],
        freshness=[], calculations=[], citations=[], context=SimpleNamespace(excluded=[]),
    )
    notices = other_notices(answer)  # type: ignore[arg-type]
    assert [(n.code, n.message) for n in notices] == [("FACTS_MISSING", missing), ("EVIDENCE_BROADENED", broadened)]
    assert notices[0].applies_to == (f"CIK {cik_of('MRDP')}", f"CIK {cik_of('HLCN')}") and notices[1].applies_to == ()


def test_an_answer_shows_one_availability_notice_however_many_issuers_are_overdue(app, monkeypatch):
    # five issuers in scope, answered three days after the demo data's last availability checks
    from datetime import timedelta

    from app.api.mock import backend as mock_backend

    build = mock_backend.rs.build_answer
    monkeypatch.setattr(mock_backend.rs, "build_answer", lambda query_id, request, now, cap=12: build(query_id, request, now + timedelta(days=3), cap))
    open_research(app, "MRDP", "HLCN", "LMBC", "IWOI", "TDAS")
    ask(app, RISK_Q)
    answer = app.session_state["cii.turns"][0].answer
    assert [w.code for w in answer.warnings].count("STALE_AVAILABILITY") == 1
    html = _html(app)
    assert html.count("Availability check overdue.") == 1 and html.count("more than 48 hours ago") == 1


def test_per_issuer_availability_texts_from_an_older_service_become_one_notice():
    from api_contract.models.common import DataWarning
    from app.domain.answer_view import availability_notice

    checked = {cik_of("MRDP"): datetime(2026, 11, 30, 0, 12, tzinfo=UTC), cik_of("HLCN"): datetime(2026, 11, 30, 0, 7, tzinfo=UTC)}
    answer = SimpleNamespace(
        warnings=[
            DataWarning(code="STALE_AVAILABILITY", message=f"SEC filing availability was last checked on {t:%Y-%m-%d %H:%M} UTC.", cik=c)
            for c, t in checked.items()
        ]
        + [DataWarning(code="FACTS_MISSING", message="Gross profit is not reported.", cik=cik_of("MRDP"))],
        freshness=[SimpleNamespace(cik=c, issuer_name=n, availability_checked_at=checked[c]) for c, n in ((cik_of("MRDP"), "Meridian"), (cik_of("HLCN"), "Halcyon"))],
        calculations=[], citations=[], context=SimpleNamespace(excluded=[]),
    )
    notice = availability_notice(answer)  # type: ignore[arg-type]
    assert notice is not None and notice.applies_to == ()
    assert notice.message.startswith(
        "SEC filing availability was last checked more than 48 hours ago for Meridian (2026-11-30 00:12 UTC) and Halcyon (2026-11-30 00:07 UTC)"
    )
    # one grouped text is shown as it is
    one = SimpleNamespace(**{**vars(answer), "warnings": [DataWarning(code="STALE_AVAILABILITY", message="Grouped text.")]})
    assert availability_notice(one).message == "Grouped text."  # type: ignore[arg-type,union-attr]
    assert availability_notice(SimpleNamespace(**{**vars(answer), "warnings": []})) is None  # type: ignore[arg-type]


# ------------------------------------------------------------------------------------------ refusal / abstention
def test_investment_advice_is_declined_with_policy_wording_and_alternatives(app):
    open_research(app, "MRDP")
    ask(app, "Should I buy this company's shares?")
    html = _html(app)
    assert "Declined — outside CII" in html and "does not give buy, sell or hold recommendations" in html
    assert "cii-block-fact" not in html and not app.session_state["cii.turns"][-1].answer.blocks
    assert any(b.label.startswith("Compare the revenue") for b in app.button)


def test_insufficient_evidence_abstains_and_suggests_in_scope_questions(app):
    open_research(app, "MRDP")
    ask(app, "What is the colour of the sky?")
    html = _html(app)
    assert "Insufficient evidence — no answer given" in html and "no answer is given rather than a guess" in html
    assert any("raw-material" in b.label for b in app.button)
    turn = app.session_state["cii.turns"][-1]
    assert turn.answer.outcome == "abstained" and not turn.answer.blocks


def test_clicking_an_alternative_asks_that_question(app):
    open_research(app, "MRDP")
    ask(app, "What is the colour of the sky?")
    alt = next(b for b in app.button if "raw-material" in b.label)
    alt.click().run()
    assert len(app.session_state["cii.turns"]) == 2 and app.session_state["cii.turns"][-1].answer.outcome in ("answered", "partial")


def test_out_of_scope_question_is_rejected_as_out_of_scope(app):
    open_research(app, "MRDP")
    ask(app, "What about Indian pharma companies?")
    assert app.session_state["cii.turns"][-1].answer.abstention.reason == "out_of_scope"


# ------------------------------------------------------------------------------------------ follow-ups, filters, context
def test_a_suggested_follow_up_is_asked_as_an_independent_question(app, env):
    # Contract 1.2.0: the backend reports conversation_context = false (earlier questions are not used
    # as context), so the UI does not send conversation fields it would ignore, and says so.
    open_research(app, "MRDP")
    ask(app, RISK_Q)
    next(b for b in app.button if b.key.endswith("-fu-0")).click().run()
    turns = app.session_state["cii.turns"]
    assert len(turns) == 2 and turns[1].answer is not None
    assert turns[1].request.follow_up_of is None and turns[1].request.conversation_id is None
    assert turns[0].request.conversation_id is None
    assert "Each question is answered on its own" in all_text(app)


def test_only_the_latest_answer_offers_follow_ups(app):
    open_research(app, "MRDP")
    ask(app, RISK_Q)
    ask(app, RISK_Q)
    first, second = ("cii-ans-1-", "cii-ans-2-")
    fu = [b for b in app.button if "-fu-" in b.key]
    assert [b.disabled for b in fu if b.key.startswith(first)] == [True, True, True]
    assert [b.disabled for b in fu if b.key.startswith(second)] == [False, False, False]


def test_filters_are_sent_with_the_question(app, env):
    from datetime import date

    open_research(app, "MRDP")
    app.date_input(key="cii-res-from").set_value(date(2026, 1, 1))
    app.multiselect(key="cii-res-forms").set_value(["10-K"])
    app.multiselect(key="cii-res-fy").set_value([2025])
    app.toggle(key="cii-res-amend").set_value(False)
    app.selectbox(key="cii-res-mode").set_value("financial")
    ask(app, RISK_Q)
    req = app.session_state["cii.turns"][0].request
    assert req.filters.filed_from == date(2026, 1, 1) and [f.value for f in req.filters.forms] == ["10-K"]
    assert req.filters.fiscal_years == [2025] and req.filters.include_amendments is False and req.mode == "financial"
    assert req.selected_ciks == [cik_of("MRDP")] and req.scope == "selected"


def test_unavailable_research_modes_are_listed_but_not_selectable(app):
    open_research(app, "MRDP")
    assert app.selectbox(key="cii-res-mode").options == ["Standard", "Financial facts"]
    assert any("Not available: Deep comparison" in c.value for c in app.caption)


def test_reversed_filter_dates_are_rejected_before_calling_the_backend(app, env):
    from datetime import date

    open_research(app, "MRDP")
    app.date_input(key="cii-res-from").set_value(date(2026, 6, 1))
    app.date_input(key="cii-res-to").set_value(date(2026, 1, 1))
    ask(app, RISK_Q)
    assert any("filters are not valid" in e.value for e in app.error) and not app.session_state["cii.turns"]


def test_industry_answer_reports_the_applied_context_and_order(app):
    open_research(app, "PNCB")
    app.radio(key="cii-res-scope").set_value("industry").run()
    ask(app, RISK_Q)
    ans = app.session_state["cii.turns"][0].answer
    assert ans.context.effective[0] == cik_of("PNCB") and len(ans.context.effective) == 12 and len(ans.context.added_by_recency) == 11
    exp = next(e for e in app.expander if e.label == "Scope and data freshness")
    text = " ".join(m.value for m in exp.markdown)
    assert "12** issuer(s) covered (cap 12)" in text and "you selected" in text and "added for this question" in text
    assert "Evidence Broadened" in _html(app)


def test_new_chat_resets_the_conversation(app):
    open_research(app, "MRDP")
    assert app.button(key="cii-res-clear").disabled  # nothing to clear yet
    ask(app, RISK_Q)
    app.button(key="cii-res-clear").click().run()
    assert app.session_state["cii.turns"] == [] and "What would you like to know?" in _html(app)


def test_composer_enforces_the_question_length_limit(app):
    open_research(app, "MRDP")
    assert app.chat_input(key="cii-composer").proto.max_chars == 2000
