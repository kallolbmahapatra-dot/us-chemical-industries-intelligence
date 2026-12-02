"""Research answer renderer: one assistant message, with its sources listed under it.

An answer is drawn block by block. Each block declares the *evidence class* of its statement and the UI re-checks
that class (``app.domain.answer_audit``): filing facts need a validated citation, calculated values need a
computed result, interpretation is labelled model-generated, missing and contradictory evidence are stated, and
anything unsupported is shown as *unverified*. Every label combines words, a glyph and a left rule — never colour
alone. All service text is HTML-escaped; the only links are validated SEC URLs.
"""

from __future__ import annotations

from collections.abc import Callable
from html import escape

import streamlit as st

from api_contract.models import CalculationResult, Citation, ResearchAnswer
from app import state
from app.domain.answer_audit import AuditedBlock, audit_answer

from .chips import chip, render_chips
from .format import EM_DASH, fmt_date, fmt_exact, fmt_metric, fmt_utc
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
    "STALE_AVAILABILITY": "Availability check overdue",
    "AVAILABILITY_STALE": "Availability check overdue",
}
REASON_LABEL = {
    "not_research_ready": "not research-ready",
    "cap_reached": "over the issuer cap",
    "not_found": "not found in the catalogue",
    "outside_scope": "outside scope",
}


def _cites(labels: list[str]) -> str:
    return "".join(f'<span class="cii-cite" title="Evidence {escape(label)}">{escape(label)}</span>' for label in labels)


def _block_html(item: AuditedBlock) -> str:
    glyph, label, hint = KIND_LABEL[item.effective]
    text = escape(item.block.text)
    extra = ""
    if item.effective == "calculation" and item.calculation:
        # one line per calculation the statement rests on (a comparison cites one per issuer)
        extra = "".join(
            f'<div class="cii-num"><b>{escape(calc.label)}{escape(" — " + calc.issuer_name if len(item.calculations) > 1 else "")}: '
            f'{escape(fmt_metric(calc.value, calc.unit, currency=calc.currency))}</b>'
            f' · {escape(calc.period.label if calc.period else EM_DASH)} · <span style="font-family:var(--cii-mono)">{escape(calc.formula)}</span></div>'
            for calc in (item.calculations or (item.calculation,))
        )
    cites = _cites([c.label for c in item.citations] if item.citations else item.block.citation_labels)
    notes = "".join(f'<div class="cii-kpi-note">{escape(n)}</div>' for n in item.notes)
    weak = ' <span class="cii-chip cii-chip-warn">▲ weak support</span>' if item.weak else ""
    return (
        f'<div class="cii-block cii-block-{item.effective}" role="group" aria-label="{escape(label)}">'
        f'<div class="cii-block-kind"><span aria-hidden="true">{glyph}</span>{escape(label)}'
        f'<span style="font-weight:500;text-transform:none;letter-spacing:0"> · {escape(hint)}</span>{weak}</div>'
        f"<div>{text}{cites}</div>{extra}{notes}</div>"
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


def merged_warnings(answer: ResearchAnswer) -> dict[tuple[str, str, str], list[str]]:
    """The answer's warnings, one entry per distinct (severity, code, message), with the issuers each applies to.

    The service reports a warning once per affected issuer. In a twelve-issuer answer that is up to twelve identical
    banners burying the answer, so the chat shows each warning once and names the issuers instead. Order is kept.
    """
    merged: dict[tuple[str, str, str], list[str]] = {}
    for w in answer.warnings:
        affected = merged.setdefault((w.severity, w.code, w.message), [])
        if w.cik and w.cik not in affected:
            affected.append(w.cik)
    return merged


def render_sources(answer: ResearchAnswer, *, key: str) -> None:
    """The citations behind one answer, directly under it: issuer, filing, locator, quoted excerpt and SEC links."""
    if not answer.citations:
        if answer.blocks:
            st.caption("This answer cites no filings.")
        return
    count = len(answer.citations)
    st.markdown(f"**Sources** · {count} citation{'s' if count != 1 else ''}")
    st.caption("Open a source to read the quoted excerpt and follow it to the SEC filing.")
    for n, c in enumerate(answer.citations):
        render_citation(c, key=f"{key}-c{n}")


def validation_chip(c: Citation) -> tuple[str, str]:
    """Label and tone of a citation's validation chip. An XBRL value or calculation input has no excerpt:
    what was verified is the citation itself (issuer, filing and value against the registry), so its chip
    does not claim a verified excerpt."""
    verified = "Excerpt verified" if c.kind == "filing_text" else "Citation verified"
    return {"verified": (verified, "ok"), "weak_support": ("Weak support", "warn"), "failed": ("Failed validation", "bad")}[c.validation]


def render_citation(c: Citation, *, key: str, expanded: bool = False) -> None:
    title = plain(f"[{c.label}] {c.issuer_name.split(' (')[0]} · {c.form.value} · filed {fmt_date(c.filing_date)}")
    with st.expander(title, expanded=expanded):
        v = validation_chip(c)
        render_chips(chip(v[0], v[1]), chip({"filing_text": "Filing text", "xbrl_fact": "XBRL fact", "calculation_input": "Calculation input"}[c.kind], "neutral"))
        st.html(
            '<dl class="cii-dl">'
            f"<dt>Issuer</dt><dd>{escape(c.issuer_name)} · CIK {escape(c.cik)}</dd>"
            f"<dt>Filing</dt><dd>{escape(c.form.value)} · accession {escape(c.accession)}</dd>"
            f"<dt>Period</dt><dd>{escape(fmt_date(c.period_end))}</dd>"
            f"<dt>Locator</dt><dd>{escape(c.locator.label)}"
            + (f" · page ≈{c.locator.page_hint} (approx.)" if c.locator.page_hint else "")
            + "</dd>"
            + (f"<dt>Filed jointly with</dt><dd>{escape(', '.join(c.co_registrants))}</dd>" if c.co_registrants else "")
            + (f"<dt>Artifact SHA-256</dt><dd style=\"font-family:var(--cii-mono);font-size:.78rem;word-break:break-all\">{escape(c.artifact_sha256)}</dd>" if c.artifact_sha256 else "")
            + "</dl>"
        )
        if c.excerpt:
            st.html(f'<blockquote style="margin:.6rem 0;padding:.4rem .8rem;border-left:3px solid var(--cii-border-strong);color:var(--cii-ink-2)">{escape(c.excerpt)}</blockquote>')
        else:
            st.caption("No text excerpt: this citation is a reported XBRL value.")
        _citation_links(c, key)
        if c.kind == "filing_text" and c.locator.section_id and st.toggle("Show surrounding section text", key=f"{key}-section"):
            sec = call(lambda: state.client().get_section(c.cik, c.accession, c.locator.section_id or ""), what="The source section")
            if sec is not None:
                st.markdown(paragraph(sec.data.text))
                st.caption(f"{plain(sec.data.label)} · locator {code(sec.data.locator)}" + (" · truncated" if sec.data.truncated else ""))


def render_calculation(calc: CalculationResult, *, key: str) -> None:
    head = plain(f"{calc.label} — {calc.issuer_name.split(' (')[0]} · {calc.period.label if calc.period else EM_DASH}")
    with st.expander(head):
        if calc.status in ("ok", "ok_with_warnings"):
            st.markdown(f"**{plain(fmt_metric(calc.value, calc.unit, currency=calc.currency))}** · formula {code(calc.formula)}")
        else:
            st.warning(f"Not computable ({calc.status.replace('_', ' ')}). No value is shown.")
        if calc.inputs:
            import pandas as pd

            st.dataframe(
                # the value exactly as filed (SEC Company Facts), not rounded: "$8.8B" hid 8,752,000,000
                pd.DataFrame([{"Input": i.label, "Concept": i.concept, "Value": fmt_exact(i.value), "Unit": i.unit, "Period": i.period.label, "Accession": i.accession} for i in calc.inputs]),
                hide_index=True, width="stretch", key=f"{key}-inputs",
            )
        for w in calc.warnings:
            st.caption(f"▲ {plain(w.message)}")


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

    if answer.blocks:
        counts = audit.counts
        parts = [
            f"{counts.get(k, 0)} {name}"
            for k, name in (("fact", "filing fact(s)"), ("calculation", "calculated"), ("interpretation", "interpretation"), ("missing_evidence", "missing evidence"), ("contradiction", "contradiction"), ("unverified", "unverified"))
            if counts.get(k)
        ]
        st.caption("Evidence classes in this answer: " + " · ".join(parts))
        st.html("".join(_block_html(b) for b in audit.blocks))
        if audit.has_unverified:
            st.html('<div class="cii-banner cii-banner-warn" role="status"><div><b>Some statements are unverified.</b> They are shown separately and are not filing facts.</div></div>')
        if audit.unresolved_labels:
            st.caption("Unresolved citation labels: " + ", ".join(audit.unresolved_labels))
    if answer.interpretation_notice:
        st.caption(answer.interpretation_notice)

    names = {f.cik: f.issuer_name.split(" (")[0] for f in answer.freshness}
    for (severity, warning_code, message), ciks in merged_warnings(answer).items():
        sev = {"info": "info", "caution": "warn", "critical": "bad"}[severity]
        who = f' <span class="cii-kpi-note">Applies to: {escape(", ".join(names.get(c, f"CIK {c}") for c in ciks))}.</span>' if ciks else ""
        title = WARNING_TITLES.get(warning_code, warning_code.replace("_", " ").title())
        st.html(f'<div class="cii-banner cii-banner-{sev}" role="status"><div><b>{escape(title)}.</b> {escape(message)}{who}</div></div>')

    render_sources(answer, key=key)

    if answer.calculations:
        st.markdown("**Calculations**")
        for n, calc in enumerate(answer.calculations):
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

