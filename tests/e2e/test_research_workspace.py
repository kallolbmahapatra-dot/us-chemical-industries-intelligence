"""Research workspace: advisory gate, scope, submission, progress, structured answers, evidence, follow-ups."""

from __future__ import annotations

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
    assert app.chat_input(key="cii-composer").disabled
    assert "Accept the visitor advisory above to enable questions" in all_text(app)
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
    assert env.mock._sessions[sid]["accepted"] == env.client.get_advisory().data.version
    assert any("accepted" in e.label.lower() for e in app.expander)


def test_advisory_page_shows_the_same_notice(app):
    goto(app, "advisory")
    assert "Before your first question" in all_text(app) or "Before you ask a question" in all_text(app)
    assert not app.exception


# ------------------------------------------------------------------------------------------ scope
def test_no_selection_in_selected_scope_disables_the_composer(app):
    open_research(app)
    assert app.chat_input(key="cii-composer").disabled
    assert "No research-ready company in scope" in _html(app)


def test_industry_scope_without_selection_covers_twelve_issuers(app):
    open_research(app)
    app.radio(key="cii-res-scope").set_value("industry").run()
    assert not app.chat_input(key="cii-composer").disabled
    chips = _html(app)
    assert chips.count("1. ") >= 1 and "12. " in chips and "0 selected by you · 12 added by most recent filing · cap 12" in all_text(app)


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


def test_suggestions_are_disabled_before_acceptance(app):
    open_research(app, "MRDP", accept=False)
    assert app.button(key="cii-sugg-feedstock_risk").disabled


def test_calculated_values_are_labelled_and_show_inputs_and_formula(app):
    open_research(app, "MRDP", "HLCN")
    ask(app, "Compare gross and operating margins for the latest fiscal year.")
    html = _html(app)
    assert "cii-block-calculation" in html and "Calculated value" in html and "deterministic engine, not the model" in html
    assert "Gross margin:" in html and "GrossProfit / Revenues" in html
    calc = next(e for e in app.expander if e.label.startswith("Gross margin"))
    assert any("formula" in m.value for m in calc.markdown) and any("Input" in df.value.columns for df in calc.dataframe)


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
    assert len(labels) == 2 and "Meridian" in labels[0] and "filed" in labels[0]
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


def test_evidence_picker_switches_between_answers(app):
    open_research(app, "MRDP")
    ask(app, RISK_Q)
    ask(app, "Compare gross and operating margins for the latest fiscal year.")
    pick = app.selectbox(key="cii-res-evidence-pick")
    assert len(pick.options) == 2 and pick.value == 1
    pick.set_value(0).run()
    assert any("[E1]" in e.label.replace("\\", "") and "10-K" in e.label for e in app.expander)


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
def test_follow_up_is_linked_to_the_previous_question(app, env):
    open_research(app, "MRDP")
    ask(app, RISK_Q)
    first = app.session_state["cii.turns"][0].state.query_id
    next(b for b in app.button if b.key.endswith("-fu-0")).click().run()
    turns = app.session_state["cii.turns"]
    assert len(turns) == 2 and turns[1].request.follow_up_of == first
    assert turns[1].request.conversation_id == turns[0].request.conversation_id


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
    assert "12** issuer(s) covered (cap 12)" in text and "you selected" in text and "added by most recent filing" in text
    assert "Evidence Broadened" in _html(app)


def test_clear_conversation_resets_turns(app):
    open_research(app, "MRDP")
    ask(app, RISK_Q)
    app.button(key="cii-res-clear").click().run()
    assert app.session_state["cii.turns"] == []


def test_composer_enforces_the_question_length_limit(app):
    open_research(app, "MRDP")
    assert app.chat_input(key="cii-composer").proto.max_chars == 2000
