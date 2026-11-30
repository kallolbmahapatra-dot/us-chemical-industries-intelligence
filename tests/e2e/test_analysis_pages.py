"""Issuer detail, company comparison, financial analysis, filings & evidence, system status."""

from __future__ import annotations

import pytest

from api_contract.models import FilingFilters
from tests.ui_support import all_text, cik_of, goto, html_text, pick_companies

MRDP, PNCB, DHCH, BSAM, NGIG, GPKC, ZNCS = (cik_of(t) for t in ("MRDP", "PNCB", "DHCH", "BSAM", "NGIG", "GPKC", "ZNCS"))


def open_issuer(app, cik):
    goto(app, "issuer")
    app.selectbox(key="cii-iss-pick").set_value(cik).run()
    assert not app.exception, [e.value for e in app.exception]
    return app


# ------------------------------------------------------------------------------------------ issuer detail
def test_issuer_page_shows_identity_eligibility_availability_quality_and_sources(app):
    open_issuer(app, MRDP)
    text = all_text(app)
    html = html_text(app)
    assert [t.value for t in app.title] == ["Issuer detail"] and [h.value for h in app.header] == ["Meridian Polymer Holdings (Demo)"]
    for needle in ("0099000101", "MRDP-DEMO", "NYSE", "SIC 2821", "Delaware, US", "Large accelerated filer", "Fiscal year end", "Latest reporting period", "FY2025"):
        assert needle in html or needle in text, needle
    assert "Business description" in text and "Synthetic fixture (not a filing)" in text
    assert "rules" in text and "SIC_IN_RANGE" in text and "2800–2899" in text  # eligibility rationale and reason codes
    assert "Last availability check" in text and "required concepts present" in text
    assert "Ingestion: complete" in html and "tracked filings indexed" in text
    assert "no link" in text  # demo issuer: no SEC links are offered
    forms = next(df.value for df in app.dataframe if "Filings (365 d)" in df.value.columns)
    assert list(forms["Form"]) == ["10-K", "10-Q", "8-K"]


def test_issuer_page_lists_filing_history_and_company_facts_coverage(app):
    open_issuer(app, MRDP)
    hist = next(df.value for df in app.dataframe if "Accession" in df.value.columns)
    assert len(hist) >= 8 and set(hist["Form"]) >= {"10-K", "10-Q", "8-K"}
    assert "SEC link" not in hist.columns  # demo filings carry no verified link, so the column is not shown
    assert not hist.isna().any().any() and "None" not in set(hist["Period"]) and "—" in set(hist["Period"])  # 8-Ks have no period
    cov = next(df.value for df in app.dataframe if "Concept" in df.value.columns)
    assert len(cov) == 10 and (cov["Present"] == "Yes").all()


def test_partial_tier_issuer_shows_missing_concepts_and_quality_issues(app):
    open_issuer(app, GPKC)
    cov = next(df.value for df in app.dataframe if "Concept" in df.value.columns)
    assert (cov["Present"] == "No").sum() == 3
    text = all_text(app) + html_text(app)
    assert "Company Facts: partial" in text and "Partial data (Tier B)" in text and "not yet indexed" in text.lower()


def test_unavailable_tier_c_issuer_cannot_be_added_and_foreign_domicile_is_not_called_us(app):
    open_issuer(app, ZNCS)
    assert app.button(key="cii-iss-toggle").disabled and app.button(key="cii-iss-ask").disabled
    open_issuer(app, DHCH)
    html = html_text(app)
    assert "Incorporated in Netherlands · US-listed" in html and "Foreign Domicile" in html and "Delaware" not in html


def test_issuer_selection_toggle_and_shortcuts(app):
    open_issuer(app, MRDP)
    app.button(key="cii-iss-toggle").click().run()
    assert app.session_state["cii.selection"] == [MRDP]
    assert app.button(key="cii-iss-toggle").label.startswith("Remove")
    app.button(key="cii-iss-toggle").click().run()
    assert app.session_state["cii.selection"] == []
    app.button(key="cii-iss-fin").click().run()
    assert app.session_state["cii.fin_cik"] == MRDP and MRDP in app.session_state["cii.selection"]


def test_issuer_page_opens_a_filing_in_the_evidence_explorer(app):
    open_issuer(app, MRDP)
    acc = app.session_state["cii.client"].list_filings(FilingFilters(cik=[MRDP], form=["10-K"])).data.items[0].accession
    app.selectbox(key="cii-iss-filing-pick").set_value(acc).run()
    app.button(key="cii-iss-open-filing").click().run()
    assert app.session_state["cii.filing_ref"] == (MRDP, acc)


def test_issuer_page_deep_link_by_query_parameter(app):
    app.query_params["cik"] = PNCB
    goto(app, "issuer")
    assert [h.value for h in app.header] == ["Pinnacle Cleaning Brands (Demo)"]


# ------------------------------------------------------------------------------------------ comparison
def compare(app, *ciks):
    goto(app, "comparison")
    app.multiselect(key="cii-cmp-ciks").set_value(list(ciks)).run()
    assert not app.exception, [e.value for e in app.exception]
    return app


def _matrix(app):
    return next(df.value for df in app.dataframe if "Metric" in df.value.columns and "Value" not in df.value.columns)


def test_comparison_needs_two_companies_and_offers_a_quick_start(app):
    goto(app, "comparison")
    assert "Choose at least two companies" in html_text(app)
    app.button(key="cii-cmp-quick").click().run()
    assert len(app.multiselect(key="cii-cmp-ciks").value) == 3 and _matrix(app) is not None


def test_comparison_covers_every_required_metric_with_one_column_per_company(app):
    compare(app, MRDP, cik_of("HLCN"), NGIG)
    m = _matrix(app)
    required = {"Revenue", "Gross profit", "Gross margin", "Operating income", "Operating margin", "Net income", "Net profit margin", "Total assets", "Total debt", "Cash and equivalents", "Operating cash flow", "Capital expenditure", "Debt to equity", "Current ratio"}
    assert required <= set(m["Metric"]) and list(m.columns) == ["Metric", "Meridian Polymer Holdings", "Halcyon Specialty Chemicals", "Northgate Industrial Gases"]
    row = m[m["Metric"] == "Revenue"].iloc[0]
    assert row["Meridian Polymer Holdings"] == "$6.4B"  # exactly what the backend computed, only formatted
    assert m[m["Metric"] == "Gross margin"].iloc[0]["Meridian Polymer Holdings"].endswith("%")


def test_every_value_has_a_source_row_with_accession_form_and_concept(app):
    compare(app, MRDP, cik_of("HLCN"))
    src = next(df.value for df in app.dataframe if "Accession" in df.value.columns and "Value" in df.value.columns)
    assert len(src) == 2 * 14
    assert (src["Accession"].str.match(r"^\d{10}-\d{2}-\d{6}$")).all() and set(src["Form"]) == {"10-K"}
    assert set(src["Concept"]) >= {"us-gaap:Revenues", "derived"}


def test_misaligned_reporting_periods_carry_an_explicit_warning(app):
    compare(app, MRDP, PNCB)
    html = html_text(app)
    assert "Periods differ" in html and "Non Aligned Fiscal Periods" in html and "comparison is approximate" in html
    periods = next(df.value for df in app.dataframe if "Period end used" in df.value.columns)
    assert set(periods["Period end used"]) == {"2025-12-31", "2026-06-30"}
    # 181 days apart: the backend marks the set not directly comparable, so the UI withholds charts until overridden
    assert "Not directly comparable" in html and not app.get("vega_lite_chart")
    app.toggle(key="cii-cmp-force").set_value(True).run()
    assert app.get("vega_lite_chart")


def test_mixed_currency_blocks_charts_until_the_visitor_overrides(app):
    compare(app, MRDP, DHCH)
    html = html_text(app)
    assert "Currencies differ" in html and "Not directly comparable" in html and "Non Usd Units" in html and "no currency conversion is performed" in html
    assert not app.get("vega_lite_chart")
    app.toggle(key="cii-cmp-force").set_value(True).run()
    assert app.get("vega_lite_chart")


def test_missing_values_are_dashes_with_a_reason_never_zero(app):
    compare(app, MRDP, BSAM)
    m = _matrix(app)
    assert m[m["Metric"] == "Total debt"].iloc[0]["Basalt Advanced Materials"] == "—"
    src = next(df.value for df in app.dataframe if "Concept" in df.value.columns and "Value" in df.value.columns)
    reason = src[(src["Company"] == "Basalt Advanced Materials") & (src["Metric"] == "Total debt")].iloc[0]
    assert "not reported separately" in reason["Concept"] and reason["Value"] == "—"
    assert "Facts Missing" in html_text(app)


def test_comparison_charts_come_with_a_table_view_and_a_text_summary(app):
    compare(app, MRDP, cik_of("HLCN"), NGIG)
    assert len(app.get("vega_lite_chart")) == 4
    assert sum(e.label == "Table view" for e in app.expander) == 4
    assert any("highest" in c.value and "lowest" in c.value for c in app.caption)


def test_period_basis_controls_enable_the_right_inputs(app):
    compare(app, MRDP, cik_of("HLCN"))
    assert not app.number_input and not app.date_input  # the default basis needs neither input
    app.selectbox(key="cii-cmp-basis").set_value("fiscal_year").run()
    assert app.number_input(key="cii-cmp-fy") is not None and not app.date_input
    app.number_input(key="cii-cmp-fy").set_value(2024).run()
    assert "FY2024" in " ".join(" ".join(map(str, df.value.values.ravel())) for df in app.dataframe if "Period" in df.value.columns)


def test_as_of_basis_resolves_each_issuer_to_the_latest_period_ending_by_that_date(app):
    from datetime import date

    compare(app, MRDP, PNCB)
    app.selectbox(key="cii-cmp-basis").set_value("as_of").run()
    assert not app.number_input
    app.date_input(key="cii-cmp-asof").set_value(date(2025, 6, 30)).run()
    assert not app.exception
    periods = next(df.value for df in app.dataframe if "Period end used" in df.value.columns)
    assert all(d <= "2025-06-30" for d in periods["Period end used"]) and set(periods["Period end used"]) == {"2024-12-31", "2025-06-30"}


# ------------------------------------------------------------------------------------------ financial analysis
def analyse(app, cik, **kw):
    goto(app, "financials")
    app.selectbox(key="cii-fin-cik").set_value(cik).run()
    for key, value in kw.items():
        getattr(app, {"frequency": "radio", "periods": "slider"}[key])(key=f"cii-fin-{key[:4] if key == 'periods' else 'freq'}").set_value(value).run()
    assert not app.exception, [e.value for e in app.exception]
    return app


def test_financials_show_every_required_analysis_group(app):
    analyse(app, MRDP)
    assert [t.label for t in app.tabs] == ["Growth", "Profitability & margins", "Leverage", "Liquidity", "Cash flow", "Capital intensity", "Returns & size"]
    assert len(app.get("vega_lite_chart")) >= 15 and not app.error


def test_historical_matrix_lists_every_period_and_metric(app):
    analyse(app, MRDP)
    m = next(df.value for df in app.dataframe if "Metric" in df.value.columns and "FY2025" in df.value.columns)
    assert list(m.columns)[1:] == ["FY2021", "FY2022", "FY2023", "FY2024", "FY2025"] and "Revenue growth (YoY)" in set(m["Metric"])
    assert m[m["Metric"] == "Revenue growth (YoY)"].iloc[0]["FY2025"].endswith("%")


def test_growth_values_are_the_backends_not_recomputed_by_the_ui(app):
    analyse(app, MRDP)
    series = app.session_state["cii.client"].get_series(__import__("api_contract.models", fromlist=["x"]).SeriesRequest(cik=MRDP, metric_ids=["revenue_growth_yoy_fy"], periods=5)).data.series[0]
    m = next(df.value for df in app.dataframe if "Metric" in df.value.columns and "FY2025" in df.value.columns)
    shown = m[m["Metric"] == "Revenue growth (YoY)"].iloc[0]
    for p in series.points:
        v = float(p.value)
        assert shown[p.period.label] == f"{'−' if v < 0 else ''}{abs(v):.1f}%"


def test_quarterly_frequency_and_period_count(app):
    analyse(app, MRDP)
    app.radio(key="cii-fin-freq").set_value("quarterly").run()
    app.slider(key="cii-fin-periods").set_value(4).run()
    m = next(df.value for df in app.dataframe if "Metric" in df.value.columns and any(str(c).startswith("Q") for c in df.value.columns))
    assert len(m.columns) == 5 and all(str(c).startswith("Q") for c in list(m.columns)[1:])


def test_not_computable_points_are_gaps_with_reasons(app):
    analyse(app, BSAM)
    text = all_text(app)
    assert "Debt components are not reported separately for this period" in text
    m = next(df.value for df in app.dataframe if "Metric" in df.value.columns and "FY2025" in df.value.columns)
    assert m[m["Metric"] == "Total debt"].iloc[0]["FY2025"] == "—"


def test_every_series_value_has_a_source_listed(app):
    analyse(app, MRDP)
    with_src = next(df.value for df in app.dataframe if "Accession" in df.value.columns and "Metric" in df.value.columns)
    assert (with_src.loc[with_src["Value"] != "—", "Accession"] != "—").all()
    assert "Calculated by the backend finance engine; the UI only formats and draws" in html_text(app)


def test_choose_a_company_prompt_when_none_selected(app):
    goto(app, "financials")
    assert "Choose a company" in html_text(app)


# ------------------------------------------------------------------------------------------ filings & evidence
def test_filing_explorer_filters_and_lists_registry_rows(app):
    goto(app, "filings")
    table = next(df.value for df in app.dataframe if "Accession" in df.value.columns)
    assert len(table) == 100  # first page
    app.multiselect(key="cii-fl-cik").set_value([MRDP]).run()
    app.multiselect(key="cii-fl-form").set_value(["10-K"]).run()
    table = next(df.value for df in app.dataframe if "Accession" in df.value.columns)
    assert set(table["Form"]) == {"10-K"} and set(table["CIK"]) == {MRDP}


def test_reversed_date_range_is_rejected(app):
    from datetime import date

    goto(app, "filings")
    app.date_input(key="cii-fl-from").set_value(date(2026, 6, 1))
    app.date_input(key="cii-fl-to").set_value(date(2026, 1, 1)).run()
    assert "The date range is reversed" in html_text(app)


def inspect(app, cik, form="10-K"):
    goto(app, "filings")
    app.multiselect(key="cii-fl-cik").set_value([cik]).run()
    app.multiselect(key="cii-fl-form").set_value([form]).run()
    first = app.session_state["cii.client"].list_filings(FilingFilters(cik=[cik], form=[form])).data.items[0]
    app.selectbox(key="cii-fl-pick").set_value(f"{cik}|{first.accession}").run()
    assert not app.exception, [e.value for e in app.exception]
    return first


def test_filing_lineage_shows_hash_stages_sections_and_xbrl(app):
    first = inspect(app, MRDP)
    text = all_text(app) + html_text(app)
    assert first.accession in text and "Processing: complete" in text and "Index ready" in text
    artifacts = next(df.value for df in app.dataframe if "SHA-256" in df.value.columns)
    assert set(artifacts["Kind"]) == {"primary document", "xbrl instance"} and artifacts["SHA-256"].str.fullmatch(r"[0-9a-f]{64}").all()
    assert (artifacts["Preserved"] == "Yes").all()
    sections = next(df.value for df in app.dataframe if "Citation locator" in df.value.columns)
    assert len(sections) == 5 and sections["Citation locator"].str.contains("#item_").all()
    assert "Processing stages" in text and "indexed" in text and "XBRL" in text and "canonical chunk" in text
    assert "No verified SEC URL is available for this filing" in text


def test_section_excerpt_preview(app):
    inspect(app, MRDP)
    app.selectbox(key="cii-fl-sec").set_value("item_1a").run()
    assert "Synthetic demonstration text" in all_text(app) and "locator" in all_text(app)


def test_unprocessed_filings_say_so_instead_of_inventing_sections(app):
    inspect(app, cik_of("ALPC"))  # metadata-only issuer
    text = all_text(app) + html_text(app)
    assert "Processing: not started" in text and "No parsed sections yet" in text and "Not indexed" in text


def test_a_filing_can_be_preselected_from_the_issuer_page(app):
    first = app.session_state["cii.client"].list_filings(FilingFilters(cik=[MRDP], form=["10-K"])).data.items[0]
    app.session_state["cii.filing_ref"] = (MRDP, first.accession)
    goto(app, "filings")
    app.multiselect(key="cii-fl-cik").set_value([MRDP]).run()
    assert app.selectbox(key="cii-fl-pick").value == f"{MRDP}|{first.accession}"


# ------------------------------------------------------------------------------------------ status
def test_status_page_covers_sources_ingestion_failures_and_readiness(app):
    goto(app, "status")
    html = html_text(app)
    text = all_text(app)
    for label in ("SEC EDGAR", "Chat model (Qwen3-8B)", "Embeddings (bge-small-en-v1.5)", "Vector index", "Database", "Object storage"):
        assert label in text, label
    assert "Overall status: degraded" in html and "Last successful refresh" in text
    assert {"Catalogue", "Availability", "Ingestion", "SEC probe", "Running", "Queued", "Failed (24 h)"} <= {m.label for m in app.metric}
    jobs = next(df.value for df in app.dataframe if "Job" in df.value.columns)
    assert {"Running", "Failed", "Succeeded", "Queued"} <= set(jobs["Status"])
    failures = next(df.value for df in app.dataframe if "Stage" in df.value.columns)
    assert failures.iloc[0]["Code"] == "PARSE_SECTION_LOW_CONFIDENCE"


def test_status_page_reports_unavailable_and_not_ready_honestly(app):
    goto(app, "status")
    text = all_text(app) + html_text(app)
    assert "points Unavailable" in text and "Index read-back has not been run" in text
    assert "Not ready" in html_text(app) and "Not checked" in html_text(app)
    assert "BAAI/bge-small-en-v1.5" in text and "384 dimensions" in text


def test_status_page_exposes_no_secrets_hosts_or_configuration(app):
    goto(app, "status")
    everything = (all_text(app) + html_text(app)).lower()
    for forbidden in ("api_key", "apikey", "bearer", "password", "103.42.50", "https://", "http://", ".qdrant.io", "supabase.co", "ca_bundle", "certificate"):
        assert forbidden not in everything, forbidden


def test_status_refresh_button_bypasses_the_cache(app, env):
    goto(app, "status")
    before = env.mock._counter
    app.button(key="cii-status-refresh").click().run()
    assert env.mock._counter > before


@pytest.mark.parametrize("page", ["dashboard", "status"])
def test_pages_are_usable_after_selection_changes(app, page):
    goto(app, "explorer")
    pick_companies(app, "MRDP")
    goto(app, page)
    assert not app.exception


def test_a_metric_without_points_and_uneven_periods_do_not_break_the_page(env):
    """Phase 3 regression: the real backend returns no points for a metric it cannot compute in any
    period (e.g. a quarter-only metric in an annual series) and different periods per metric. The
    mock never did, and the page raised KeyError('Value'); it must show the gap and the full matrix."""
    from tests.ui_support import new_app

    original = env.mock._h_getFinancialSeries

    def sparse(p, q, b, s):  # type: ignore[no-untyped-def]
        series, meta = original(p, q, b, s)
        first, second, *rest = series.series
        trimmed = [first.model_copy(update={"points": []}), second.model_copy(update={"points": second.points[-2:]}), *rest]
        return series.model_copy(update={"series": trimmed}), meta

    env.mock._h_getFinancialSeries = sparse
    app = new_app(env.client)
    app.run()
    analyse(app, MRDP)
    text = " ".join(c.value for c in app.caption)
    assert "No computable values for these periods." in text
    matrix = next(df.value for df in app.dataframe if "Metric" in df.value.columns)
    assert {"FY2021", "FY2025"} <= set(matrix.columns) and not matrix.isna().any().any()
