"""Research answer renderer: one assistant message, laid out for reading (UI rework, 2026-12-02).

Order: the outcome and headline; a **summary** of the answer's statements; **one** filing-availability notice;
the **key metrics** (each engine result once, one table, unit and period explicit); **missing evidence and
caveats**; the **sources**, grouped by company and filing; the **calculation details** (formula and filed
inputs, once per calculation); scope and freshness. What is drawn is decided in ``app.domain.answer_view``.

Each statement declares its *evidence class* and the UI re-checks that class (``app.domain.answer_audit``):
filing facts need a validated citation, calculated values need a computed result, interpretation is labelled
model-generated, missing and contradictory evidence are stated, and anything unsupported is shown as
*unverified*. Every label combines words, a glyph and a left rule — never colour alone. All service text is
HTML-escaped; the only links are validated SEC URLs.
"""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from html import escape

import streamlit as st

from api_contract.models import CalculationResult, Citation, ResearchAnswer
from app import state
from app.domain.answer_audit import AuditedBlock, audit_answer
from app.domain.answer_view import (
    AVAILABILITY_TITLE,
    NOT_COMPUTED_TEXT,
    MetricTable,
    Notice,
    availability_notice,
    basis,
    evidence_by_company,
    metric_table,
    other_notices,
    sentence,
    short_name,
    split_tables,
    unique_calculations,
)

from .chips import chip, render_chips
from .format import EM_DASH, MINUS, fmt_date, fmt_exact, fmt_metric, fmt_utc, to_decimal
from .guard import call
from .safe import code, paragraph, plain
from .sec_links import is_valid_archive_url

KIND_LABEL = {
    "fact": ("◼", "Filing fact", "supported by cited filing text"),
    "calculation": ("∑", "Calculated value", "deterministic engine, not the model"),
    "interpretation": ("✎", "Model-generated interpretation", "not a statement from a filing"),
    "missing_evidence": ("∅", "Missing evidence", "the filings in scope do not say"),
    "contradiction": ("⇄", "Contradictory evidence", "sources disagree"),
    "unverified": ("?", "Unverified statement", "no validated support"),
}
OUTCOME_CHIP = {
    "answered": ("Answered", "ok"),
    "partial": ("Partial answer", "warn"),
    "abstained": ("Insufficient evidence — no answer given", "warn"),
    "refused": ("Declined — outside CII's policy", "info"),
}
# Banner titles that the warning code alone would make misleading (6.6, 2026-12-02: "Stale Availability"
# read as "the data is stale" when only the 48-hour availability check was overdue).
WARNING_TITLES = {
    "STALE_AVAILABILITY": AVAILABILITY_TITLE,
    "AVAILABILITY_STALE": AVAILABILITY_TITLE,
}
REASON_LABEL = {
    "not_research_ready": "not research-ready",
    "cap_reached": "over the issuer cap",
    "not_found": "not found in the catalogue",
    "outside_scope": "outside scope",
}


def _cites(labels: list[str] | tuple[str, ...]) -> str:
    return "".join(f'<span class="cii-cite" title="Evidence {escape(label)}">{escape(label)}</span>' for label in labels)


def _table_html(header: tuple[str, ...], rows: tuple[tuple[str, ...], ...], *, caption: str = "") -> str:
    head = "".join(f'<th scope="col">{escape(h)}</th>' for h in header)
    body = "".join(
        "<tr>" + "".join(f'<td data-label="{escape(header[n] if n < len(header) else "")}">{escape(cell)}</td>' for n, cell in enumerate(row)) + "</tr>"
        for row in rows
    )
    cap = f"<caption>{escape(caption)}</caption>" if caption else ""
    return f'<div class="cii-table-wrap"><table class="cii-table cii-stack">{cap}<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def _text_html(text: str, cites: str) -> str:
    """A statement's words; a Markdown pipe table inside it is drawn as a table, never as raw pipes."""
    parts = split_tables(text)
    out = []
    for n, part in enumerate(parts):
        last = n == len(parts) - 1
        if part.kind == "table":
            out.append(_table_html(part.header, part.rows))
            if last and cites:
                out.append(f'<div class="cii-block-text">{cites}</div>')
        else:
            out.append(f'<div class="cii-block-text">{escape(part.text)}{cites if last else ""}</div>')
    return "".join(out)


def _block_html(item: AuditedBlock) -> str:
    glyph, label, hint = KIND_LABEL[item.effective]
    cites = _cites([c.label for c in item.citations] if item.citations else item.block.citation_labels)
    notes = "".join(f'<div class="cii-kpi-note">{escape(n)}</div>' for n in item.notes)
    weak = ' <span class="cii-chip cii-chip-warn">▲ weak support</span>' if item.weak else ""
    return (
        f'<div class="cii-block cii-block-{item.effective}" role="group" aria-label="{escape(label)}">'
        f'<div class="cii-block-kind"><span aria-hidden="true">{glyph}</span>{escape(label)}'
        f'<span class="cii-block-hint"> · {escape(hint)}</span>{weak}</div>'
        f"{_text_html(item.block.text, cites)}{notes}</div>"
    )


def _section_title(text: str) -> str:
    return f'<h5 class="cii-section-title">{escape(text)}</h5>'


def _notice_html(notice: Notice) -> str:
    sev = {"info": "info", "caution": "warn", "critical": "bad"}[notice.severity]
    who = f' <span class="cii-kpi-note">{escape(sentence("Applies to: " + ", ".join(notice.applies_to)))}</span>' if notice.applies_to else ""
    return f'<div class="cii-banner cii-banner-{sev}" role="status"><div><b>{escape(notice.title)}.</b> {escape(notice.message)}{who}</div></div>'


def _metrics_html(table: MetricTable) -> str:
    """Key metrics: one row per metric definition, one column per issuer and period, one unit per row."""
    head = '<th scope="col">Metric</th><th scope="col">Unit</th>' + "".join(
        f'<th scope="col" class="num">{escape(c.issuer)}<span class="cii-col-period">{escape(c.period)}</span></th>' for c in table.columns
    )
    rows = []
    flagged = False
    for row in table.rows:
        cells = []
        for column, cell in zip(table.columns, row.cells, strict=True):
            where = escape(f"{column.issuer} · {column.period}")
            if cell is None:
                cells.append(f'<td class="num cii-absent" data-label="{where}"><span aria-hidden="true">{EM_DASH}</span><span class="cii-sr">not part of this answer</span></td>')
                continue
            flag = ""
            if cell.flagged:
                flagged = True
                flag = '<span class="cii-flag" aria-hidden="true">▲</span><span class="cii-sr">with a data warning</span>'
            css = "num" if cell.available else "num cii-na"
            # the value on its own line so the column's figures align; its markers and evidence labels beneath it
            meta = f'<span class="cii-cell-meta">{flag}{_cites(cell.citation_labels)}</span>' if flag or cell.citation_labels else ""
            cells.append(f'<td class="{css}" data-label="{where}"><span class="cii-cell"><span class="cii-val">{escape(cell.text)}</span>{meta}</span></td>')
        tag = f'<span class="cii-basis cii-basis-{row.basis.lower()}">{escape(row.basis)}</span>'
        rows.append(f'<tr><th scope="row">{escape(row.label)}{tag}</th><td class="cii-unit" data-label="Unit">{escape(row.unit or EM_DASH)}</td>{"".join(cells)}</tr>')
    caption = (
        "Reported: a value as filed in SEC XBRL data. Calculated: computed by the CII engine from filed values. "
        f"Negative values carry a minus sign ({MINUS}). Not available: the filings in scope do not provide it."
        + (" ▲ The value carries a data warning; see Calculation details." if flagged else "")
    )
    return (
        _section_title("Key metrics")
        + '<div class="cii-table-wrap" role="region" aria-label="Key metrics" tabindex="0"><table class="cii-table cii-metrics">'
        f"<caption>{escape(caption)}</caption><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
    )


def _citation_links(c: Citation, key: str) -> None:
    doc_ok = is_valid_archive_url(c.sec_document_url, accession=c.accession, cik=c.cik)
    idx_ok = is_valid_archive_url(c.sec_index_url, accession=c.accession, cik=c.cik)
    cols = st.columns(2)
    if doc_ok:
        cols[0].link_button("Open on SEC.gov", c.sec_document_url or "", key=f"{key}-doc", icon=":material/open_in_new:")
    if idx_ok:
        cols[1].link_button("Filing index", c.sec_index_url or "", key=f"{key}-idx", icon=":material/folder_open:")
    if not (doc_ok or idx_ok):
        st.caption("SEC link unavailable: the backend did not provide a verified SEC URL for this filing.")


def render_sources(answer: ResearchAnswer, *, key: str) -> None:
    """The citations behind one answer, directly under it, grouped by company and then by filing."""
    if not answer.citations:
        if answer.blocks:
            st.caption("This answer cites no filings.")
        return
    count = len(answer.citations)
    st.markdown(f"**Sources** · {count} citation{'s' if count != 1 else ''}")
    st.caption("Grouped by company and filing. Open a source to read the quoted excerpt and follow it to the SEC filing.")
    n = 0
    for company in evidence_by_company(answer):
        cites = company.citation_count
        st.html(
            f'<div class="cii-company"><span class="cii-company-name">{escape(company.name)}</span>'
            f'<span class="cii-company-meta">CIK {escape(company.cik)} · {cites} citation{"s" if cites != 1 else ""}</span></div>'
        )
        for filing in company.filings:
            st.html(f'<div class="cii-filing">{escape(filing.title)}</div>')
            for c in filing.citations:
                render_citation(c, key=f"{key}-c{n}")
                n += 1


def validation_chip(c: Citation) -> tuple[str, str]:
    """Label and tone of a citation's validation chip. An XBRL value or calculation input has no excerpt:
    what was verified is the citation itself (issuer, filing and value against the registry), so its chip
    does not claim a verified excerpt."""
    verified = "Excerpt verified" if c.kind == "filing_text" else "Citation verified"
    return {"verified": (verified, "ok"), "weak_support": ("Weak support", "warn"), "failed": ("Failed validation", "bad")}[c.validation]


def citation_title(c: Citation) -> str:
    """"[E1] 10-K · Item 1A — Risk Factors": the company and filing date head the group the source sits in."""
    return f"[{c.label}] {c.form.value} · {c.locator.label}"


def render_citation(c: Citation, *, key: str, expanded: bool = False) -> None:
    with st.expander(plain(citation_title(c)), expanded=expanded):
        if c.excerpt:
            st.html(f'<blockquote class="cii-excerpt">{escape(c.excerpt)}</blockquote>')
        v = validation_chip(c)
        render_chips(chip(v[0], v[1]), chip({"filing_text": "Filing text", "xbrl_fact": "XBRL fact", "calculation_input": "Calculation input"}[c.kind], "neutral"))
        st.html(
            '<dl class="cii-dl">'
            f"<dt>Issuer</dt><dd>{escape(c.issuer_name)} · CIK {escape(c.cik)}</dd>"
            f"<dt>Filing</dt><dd>{escape(c.form.value)} · filed {escape(fmt_date(c.filing_date))} · accession {escape(c.accession)}</dd>"
            f"<dt>Period</dt><dd>{escape(fmt_date(c.period_end))}</dd>"
            f"<dt>Locator</dt><dd>{escape(c.locator.label)}"
            + (f" · page ≈{c.locator.page_hint} (approx.)" if c.locator.page_hint else "")
            + "</dd>"
            + (f"<dt>Filed jointly with</dt><dd>{escape(', '.join(c.co_registrants))}</dd>" if c.co_registrants else "")
            + (f"<dt>Artifact SHA-256</dt><dd style=\"font-family:var(--cii-mono);font-size:.78rem;word-break:break-all\">{escape(c.artifact_sha256)}</dd>" if c.artifact_sha256 else "")
            + "</dl>"
        )
        if not c.excerpt:
            st.caption("No text excerpt: this citation is a reported XBRL value.")
        _citation_links(c, key)
        if c.kind == "filing_text" and c.locator.section_id and st.toggle("Show surrounding section text", key=f"{key}-section"):
            sec = call(lambda: state.client().get_section(c.cik, c.accession, c.locator.section_id or ""), what="The source section")
            if sec is not None:
                st.markdown(paragraph(sec.data.text))
                st.caption(f"{plain(sec.data.label)} · locator {code(sec.data.locator)}" + (" · truncated" if sec.data.truncated else ""))


def _exact(calc: CalculationResult) -> str:
    """The computed value before display rounding: whole currency units, or four decimals."""
    v = to_decimal(calc.value)
    if v is None:
        return EM_DASH
    sign = MINUS if v < 0 else ""
    if calc.unit == "usd":
        return f"{sign}{abs(v):,f} {calc.currency or 'USD'}"
    unit = {"percent": "%", "multiple": "×", "days": " days"}.get(calc.unit or "", "")
    return f"{sign}{abs(v).quantize(Decimal('0.0001')):,}{unit}"


def calculation_title(calc: CalculationResult) -> str:
    return f"{calc.label} — {short_name(calc.issuer_name)} · {calc.period.label if calc.period else EM_DASH} · {basis(calc)}"


def calculation_html(calc: CalculationResult) -> str:
    computed = calc.status in ("ok", "ok_with_warnings")
    how = "Reported value as filed (SEC XBRL)" if basis(calc) == "Reported" else "Calculated by the CII engine from filed values"
    value = (
        f'<b>{escape(fmt_metric(calc.value, calc.unit, currency=calc.currency))}</b> <span class="cii-muted">(unrounded: {escape(_exact(calc))})</span>'
        if computed
        else escape(f"{NOT_COMPUTED_TEXT.get(calc.status, 'Not computable')}. No value is shown"
                    + ("; the reason is listed below." if calc.warnings else "."))
    )
    rows = [
        f"<dt>Value</dt><dd>{value}</dd>",
        f"<dt>Basis</dt><dd>{escape(how)}</dd>",
        f'<dt>Formula</dt><dd><code class="cii-formula">{escape(calc.formula)}</code></dd>',
    ]
    if calc.citation_labels:
        rows.append(f"<dt>Evidence</dt><dd>{_cites(calc.citation_labels)}</dd>")
    out = f'<dl class="cii-dl">{"".join(rows)}</dl>'
    if calc.inputs:
        header = ("Input", "XBRL concept", "Value as filed", "Unit", "Period", "Accession")
        numeric = {"Value as filed": ' class="num"', "XBRL concept": ' class="cii-wrap"', "Unit": ' class="cii-nowrap"', "Period": ' class="cii-nowrap"', "Accession": ' class="cii-nowrap"'}
        body = "".join(
            "<tr>"
            + "".join(
                f'<td data-label="{escape(h)}"{numeric.get(h, "")}>{escape(v)}</td>'
                for h, v in zip(header, (i.label, i.concept, fmt_exact(i.value).replace("-", MINUS), i.unit, i.period.label, i.accession), strict=True)
            )
            + "</tr>"
            for i in calc.inputs
        )
        head = "".join(f'<th scope="col"{numeric.get(h, "")}>{escape(h)}</th>' for h in header)
        out += (
            '<div class="cii-table-wrap"><table class="cii-table cii-stack cii-inputs"><caption>Inputs, exactly as filed</caption>'
            f"<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"
        )
    if calc.warnings:
        out += '<ul class="cii-calc-warnings">' + "".join(f"<li>▲ {escape(w.message)}</li>" for w in calc.warnings) + "</ul>"
    return f'<div class="cii-calc">{out}</div>'


def render_calculation(calc: CalculationResult, *, key: str) -> None:
    with st.expander(plain(calculation_title(calc))):
        st.html(calculation_html(calc))


def render_answer(
    answer: ResearchAnswer,
    *,
    key: str,
    on_ask: Callable[[str], None] | None = None,
    is_latest: bool = True,
) -> None:
    label, kind = OUTCOME_CHIP[answer.outcome]
    audit = audit_answer(answer)
    render_chips(chip(label, kind))
    if answer.headline:
        st.markdown(f"#### {plain(answer.headline)}")

    if answer.abstention:
        st.html(
            f'<div class="cii-banner cii-banner-{"info" if answer.outcome == "refused" else "warn"}" role="status"><div>'
            f"<b>{escape('Declined' if answer.outcome == 'refused' else 'Not enough evidence')}.</b> {escape(answer.abstention.message)}</div></div>"
        )
        if answer.abstention.suggestions and on_ask is not None:
            st.caption("Try instead:")
            for n, s in enumerate(answer.abstention.suggestions):
                st.button(s, key=f"{key}-sugg-{n}", on_click=on_ask, args=(s,), icon=":material/arrow_forward:", disabled=not is_latest)

    statements = [b for b in audit.blocks if b.effective != "missing_evidence"]
    missing = [b for b in audit.blocks if b.effective == "missing_evidence"]
    if audit.blocks:
        counts = audit.counts
        parts = [
            f"{counts.get(k, 0)} {name}"
            for k, name in (("fact", "filing fact(s)"), ("calculation", "calculated"), ("interpretation", "interpretation"), ("missing_evidence", "missing evidence"), ("contradiction", "contradiction"), ("unverified", "unverified"))
            if counts.get(k)
        ]
        st.caption("Evidence classes in this answer: " + " · ".join(parts))
    if statements:
        st.html(_section_title("Summary") + "".join(_block_html(b) for b in statements))
    if audit.has_unverified:
        st.html('<div class="cii-banner cii-banner-warn" role="status"><div><b>Some statements are unverified.</b> They are shown separately and are not filing facts.</div></div>')
    if audit.unresolved_labels:
        st.caption("Unresolved citation labels: " + ", ".join(audit.unresolved_labels))
    if answer.interpretation_notice:
        st.caption(answer.interpretation_notice)

    # one filing-availability notice for the whole answer, however many issuers it names
    notice = availability_notice(answer)
    if notice is not None:
        st.html(_notice_html(notice))

    table = metric_table(answer)
    if table is not None:
        st.html(_metrics_html(table))

    caveats = other_notices(answer, WARNING_TITLES)
    if missing or caveats:
        st.html(_section_title("Missing evidence and caveats") + "".join(_block_html(b) for b in missing) + "".join(_notice_html(n) for n in caveats))

    render_sources(answer, key=key)

    calculations = unique_calculations(answer)
    if calculations:
        st.markdown("**Calculation details**")
        st.caption("The formula and the filed inputs behind each value in this answer, once per calculation.")
        for n, calc in enumerate(calculations):
            render_calculation(calc, key=f"{key}-calc-{n}")

    with st.expander("Scope and data freshness", icon=":material/schedule:"):
        ctx = answer.context
        names = {f.cik: f for f in answer.freshness}
        st.markdown(f"**{len(ctx.effective)}** issuer(s) covered (cap {ctx.cap}) — in this order:")
        lines = []
        for n, cik in enumerate(ctx.effective, start=1):
            f = names.get(cik)
            who = plain(f.issuer_name) if f else code(cik)
            origin = "you selected" if cik in ctx.user_selected else "added for this question"
            fresh = ""
            if f:
                # "stale" described the age of the availability check, not of the data (6.6, 2026-12-02)
                fresh = f" · latest filing {fmt_date(f.latest_filing_date)} · availability checked {plain(fmt_utc(f.availability_checked_at))}" + (" · check overdue" if f.stale else "")
            lines.append(f"{n}. {who} — {origin}{fresh}")
        st.markdown("\n".join(lines) or "_No issuers._")
        for ex in ctx.excluded:
            st.caption(f"Left out: {plain(ex.name)} — {REASON_LABEL.get(ex.reason, ex.reason)}.")

    if answer.follow_ups and on_ask is not None and answer.outcome in ("answered", "partial"):
        st.caption("Follow-up questions")
        for n, q in enumerate(answer.follow_ups):
            st.button(q, key=f"{key}-fu-{n}", on_click=on_ask, args=(q,), icon=":material/subdirectory_arrow_right:", disabled=not is_latest)
    st.caption(f"{plain(answer.disclaimer)} · Run {code(answer.trace_id)} · {plain(fmt_utc(answer.generated_at))}")

