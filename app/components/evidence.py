"""Renderers for warnings, citations, calculations and freshness (J §5, §6, §7).

All data-derived values are escaped; SEC links are rendered only after structural validation, and are
disabled (with an explanation) for synthetic demo filings because no such document exists on SEC.gov.

SEC link validation in the UI (H §8.2 rule V4, UI-PRO-07): an Archive URL is built from the filing's verified
``archive_cik`` — for a co-registrant (joint) filing that is one filer's CIK and the URL is valid for every
filer. The UI therefore never compares a URL with the *cited issuer's* CIK. A link is shown only when it checks
out against structure (host, scheme, path shape, accession, document name) **and** the filing's archive CIK as
supplied by filing metadata (UI-04): a ``FilingRef`` — carried by the answer's calculations or returned by the
filing registry (P-UI-04) for the cited accession. `Citation` itself carries no ``archive_cik`` (UI-GAP-06).
Without an established archive CIK, or for a citation that failed validation, no link is shown.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from decimal import Decimal
from urllib.parse import urlsplit
from uuid import UUID

import streamlit as st

from cii.contracts.agent import DataWarning
from cii.contracts.answers import IssuerFreshness
from cii.contracts.app_views import MetricSummary
from cii.contracts.calc import CalculationResult
from cii.contracts.citations import Citation
from cii.contracts.enums import CitationValidationStatus, ErrorCode, EvidenceKind
from cii.contracts.filing import FilingRef
from cii.contracts.ids import ACCESSION_RE, CIK_RE
from cii.contracts.warning_texts import WARNING_CATEGORY, WARNING_SEVERITY

from . import badges
from .format import fmt_date, fmt_et, fmt_usd_m, period_range
from .safe import code, md_escape, plain, validated_sec_url

DEMO_LINK_HELP = (
    "Synthetic demo filing: this fictional accession does not exist on SEC.gov, so the link is "
    "disabled. In live mode the button opens the verified SEC document."
)

_SEVERITY_ORDER = {"critical": 0, "caution": 1, "info": 2}


# ------------------------------------------------------------------------------------------ warnings
def render_warnings(
    warnings: Iterable[DataWarning], names: dict[UUID, str], key: str, *, title: str | None = "Warnings & data quality"
) -> None:
    ws = list(warnings)
    if not ws:
        return
    if title:
        st.markdown(f"### {title}")
    ws.sort(key=lambda w: (_SEVERITY_ORDER[WARNING_SEVERITY.get(w.code, "info")], w.code.value))
    for i, w in enumerate(ws):
        sev = WARNING_SEVERITY.get(w.code, "info")
        icon = {"critical": ":material/error:", "caution": ":material/warning:", "info": ":material/info:"}[sev]
        who = f" · {plain(names[w.issuer_id], 48)}" if w.issuer_id and w.issuer_id in names else ""
        with st.container(key=f"cii-warn-{sev}-{key}-{i}"):
            st.markdown(
                f"{icon} **{WARNING_CATEGORY.get(w.code, 'Note')}**{who} — {md_escape(w.message)}",
                help=f"Warning code: {w.code.value}",
            )


# ------------------------------------------------------------------------------------------ SEC links
def _archive_dir(url: str) -> str:
    """'{cik}/{accession_nodash}' of a structurally valid Archive URL."""
    segs = urlsplit(url).path.split("/")
    return f"{segs[4]}/{segs[5]}"


LINK_PENDING = "SEC link pending verification"
LINK_NO_ARCHIVE_CIK = (
    "SEC link not shown: the filing's archive CIK is not established by the filing metadata, so the link cannot "
    "be validated."
)
LINK_FAILED = "SEC link failed validation and is not shown."
LINK_CITATION_FAILED = "SEC links are not shown because this citation failed validation."


def _cik10(value: object) -> str | None:
    """A well-formed 10-digit archive CIK, else None (a malformed value is treated as missing, never trusted)."""
    return value if isinstance(value, str) and CIK_RE.match(value) else None


def archive_cik_for(
    accession: str | None, refs: Iterable[FilingRef], registry: Mapping[str, Iterable[str]]
) -> str | None:
    """The archive CIK that filing metadata establishes for ``accession``: every verified value reported by the
    answer's own ``FilingRef``s and by the filing registry must agree. Missing, malformed or conflicting → None."""
    if not accession or not ACCESSION_RE.match(accession):
        return None
    found = {r.archive_cik for r in refs if r.accession_number == accession and r.archive_cik is not None}
    found |= set(registry.get(accession, ()))
    if len(found) != 1:
        return None
    return _cik10(next(iter(found)))


def sec_links(
    doc_url: str | None,
    index_url: str | None,
    *,
    accession: str | None,
    archive_cik: str | None,
    demo: bool,
    key: str,
    citation_failed: bool = False,
) -> None:
    """Render 'Open on SEC.gov' and 'Filing index' actions for a filing, or explain why they are absent.

    ``archive_cik`` is the filing's archive CIK as established by filing metadata (``FilingRef`` or the filing
    registry), else ``None`` — never the cited issuer's CIK, which differs for co-registrant filings (see module
    docstring). With ``None``, or for a citation that failed validation, no link is shown (UI-04).
    """
    if doc_url is None and index_url is None:
        st.caption(f":material/link_off: {LINK_PENDING} · accession {code(accession or '—')}")
        return
    if citation_failed:
        st.caption(f":material/gpp_bad: {LINK_CITATION_FAILED}")
        return
    cik = _cik10(archive_cik)
    if cik is None:
        st.caption(f":material/link_off: {LINK_NO_ARCHIVE_CIK} Accession {code(accession or '—')}.")
        return
    doc = validated_sec_url(doc_url, accession=accession, cik=cik)
    idx = validated_sec_url(index_url, accession=accession, cik=cik)
    same_dir = not (doc and idx) or _archive_dir(doc) == _archive_dir(idx)  # both links from one archive folder
    if (doc_url and doc is None) or (index_url and idx is None) or not same_dir:
        st.caption(f":material/gpp_bad: {LINK_FAILED}")
        return
    with st.container(horizontal=True, key=f"cii-links-{key}"):
        if demo:
            st.button(
                "Open on SEC.gov", icon=":material/open_in_new:", disabled=True, help=DEMO_LINK_HELP, key=f"{key}-doc"
            )
            st.button("Filing index", icon=":material/list_alt:", disabled=True, help=DEMO_LINK_HELP, key=f"{key}-idx")
        else:
            if doc:
                st.link_button("Open on SEC.gov", doc, icon=":material/open_in_new:")
            if idx:
                st.link_button("Filing index", idx, icon=":material/list_alt:")


# ------------------------------------------------------------------------------------------ citations
def render_citation(c: Citation, *, demo: bool, key: str, archive_cik: str | None = None) -> None:
    with st.container(key=f"cii-cite-{key}-{c.citation_no}"):
        head = f":violet-badge[{c.citation_no}] **{plain(c.issuer.name, 60)}** {badges.form_badge(c.form)}"
        if c.kind == EvidenceKind.CATALOGUE:
            st.markdown(head)
            st.caption(f"Catalogue availability run · checked {fmt_et(c.catalogue_checked_at)}")
            return
        st.markdown(head)
        meta = [f"Filed {fmt_date(c.filing_date)}"]
        if c.report_period_end:
            meta.append(f"period ending {fmt_date(c.report_period_end)}")
        if c.section_title:
            meta.append(plain(c.section_title, 90))
        if c.page_hint:
            meta.append(plain(c.page_hint))
        st.caption(" · ".join(meta))
        if c.joint_filers:
            st.caption("Filed jointly with " + ", ".join(plain(j.name, 40) for j in c.joint_filers))
        if c.quote_excerpt:
            st.markdown("> " + md_escape(" ".join(c.quote_excerpt.split())))
        elif c.kind == EvidenceKind.CALCULATION:
            st.caption(
                ":material/functions: Deterministic calculation from reported XBRL values in this basis "
                "filing — see the calculation trace."
            )
        with st.container(horizontal=True, vertical_alignment="center", key=f"cii-cite-foot-{key}-{c.citation_no}"):
            st.markdown(
                badges.CITATION[c.validation.status],
                help="Checks: "
                + (
                    ", ".join(f"{md_escape(k)}={'pass' if v else 'fail'}" for k, v in c.validation.checks.items())
                    or "none recorded"
                ),
            )
            if ErrorCode.CITATION_URL_UNVERIFIED in c.validation.errors:
                st.caption("URL unverified (text reference only)")
        sec_links(
            c.sec_document_url,
            c.sec_filing_index_url,
            accession=c.accession_number,
            archive_cik=archive_cik,  # from filing metadata (UI-GAP-06); never c.issuer.cik (co-registrants)
            demo=demo,
            key=f"{key}-{c.citation_no}",
            citation_failed=c.validation.status == CitationValidationStatus.INVALID,
        )


def render_citations(
    citations: list[Citation],
    *,
    demo: bool,
    key: str,
    inline_limit: int = 4,
    archive_ciks: Mapping[str, str | None] | None = None,
) -> None:
    """``archive_ciks`` maps a cited accession to the archive CIK established by filing metadata."""
    if not citations:
        return
    ciks = archive_ciks or {}
    st.markdown(f"### Sources · {len(citations)}")
    first, rest = citations[:inline_limit], citations[inline_limit:]
    cols = st.columns(2) if len(first) > 1 else [st.container()]
    for i, c in enumerate(first):
        with cols[i % len(cols)]:
            render_citation(c, demo=demo, key=key, archive_cik=ciks.get(c.accession_number or ""))
    if rest:
        with st.expander(f"Show {len(rest)} more source{'s' if len(rest) != 1 else ''}", icon=":material/menu_book:"):
            cols2 = st.columns(2)
            for i, c in enumerate(rest):
                with cols2[i % 2]:
                    render_citation(c, demo=demo, key=key, archive_cik=ciks.get(c.accession_number or ""))


# ------------------------------------------------------------------------------------------ calculations
def fmt_fact_value(v: Decimal | None, unit: str | None) -> str:
    """A reported fact value in its own unit (UI-06): only US-dollar amounts get a dollar sign. Inputs used to be
    shown as "$…M" whatever their unit, so share counts and per-share amounts read as dollar millions."""
    if v is None:
        return "—"
    u = (unit or "").strip()
    sign = "−" if v < 0 else ""
    if u == "USD":
        return fmt_usd_m(v)
    if u.lower() in ("usd/shares", "usd/share", "usd-per-shares"):
        return f"{sign}${abs(v):,.2f} per share"
    if u.lower() == "shares":
        return f"{sign}{abs(v) / Decimal(1_000_000):,.1f}M shares"
    if u.lower() == "pure":
        return f"{sign}{abs(v).normalize():f}"
    return f"{sign}{abs(v):,} {u}".rstrip()


def render_calculation(
    c: CalculationResult,
    *,
    issuer_name: str,
    metric: MetricSummary | None,
    demo: bool,
    key: str,
    show_trace: bool = True,
) -> None:
    with st.container(key=f"cii-calc-{key}"):
        top_l, top_r = st.columns([4, 1.4], vertical_alignment="top")
        with top_l:
            st.markdown(f"**{plain(metric.name if metric else c.metric_id)}**")
            st.caption(
                f"{plain(issuer_name, 60)} · {plain(c.period_label)} · "
                f"{period_range(c.trace.period_start, c.trace.period_end)}"
            )
        with top_r, st.container(horizontal=True, horizontal_alignment="right", key=f"cii-calcstatus-{key}"):
            st.markdown(badges.CALC[c.status])
        with st.container(key=f"cii-calcvalue-{key}"):
            st.markdown(
                md_escape(c.trace.display_value)
                if c.trace.display_value
                else ("Not computable" if c.status.value == "not_computable" else "Not meaningful")
            )
        unit = {"ratio": "Ratio", "USD": "US dollars"}.get(c.unit or "", c.unit or "—")
        rounding = c.trace.rounding
        st.caption(
            f"Unit: {unit} · displayed as {rounding.display.replace('_', ' ')}, {rounding.decimals} "
            f"decimal{'s' if rounding.decimals != 1 else ''}, {rounding.mode.replace('_', ' ').lower()}"
        )
        if metric:
            st.markdown(f"Formula {code(metric.formula)} — {md_escape(metric.definition)}")
            if metric.not_equivalent_to:
                st.caption("Not equivalent to: " + "; ".join(md_escape(n) for n in metric.not_equivalent_to))
        rows = ["| Input | Concept | XBRL tag | Value | Period | Source filing |", "|---|---|---|---|---|---|"]
        for i in c.trace.inputs:
            if i.input_metric_id:
                rows.append(
                    f"| {plain(i.role)} | metric {code(i.input_metric_id)} | — | — | — | "
                    f"{plain(i.selection_reason, 50)} |"
                )
                continue
            f = i.fact
            if f is None:
                rows.append(f"| {plain(i.role)} | {plain(i.concept_group or '—')} | — | **missing** | — | — |")
                continue
            rows.append(
                f"| {plain(i.role)} | {plain(i.concept_group or '—')} | {code(f.tag)} | "
                f"{md_escape(fmt_fact_value(f.value_numeric, f.unit))} | "
                f"{period_range(f.period_start, f.period_end)} | "
                f"{plain(f.form)} filed {fmt_date(f.filed_date)} · {code(f.accession_number)} |"
            )
        if c.trace.inputs:
            st.markdown("\n".join(rows))
        if c.warnings:
            render_warnings(c.warnings, {c.issuer_id: issuer_name}, key=f"calc-{key}", title=None)
        if show_trace:
            with st.expander("Calculation trace", icon=":material/account_tree:"):
                _trace(c, demo=demo, key=key)


def _trace(c: CalculationResult, *, demo: bool, key: str) -> None:
    t = c.trace
    steps = ["| # | Operation | Operands | Result |", "|---|---|---|---|"]
    for n, s in enumerate(t.steps, start=1):
        result = (
            "—" if s.result is None else md_escape(f"{s.result:.10g}" if abs(s.result) < 1000 else f"{s.result:,.0f}")
        )
        op = s.rule_name or s.op
        steps.append(f"| {n} | {code(op)} | {md_escape(', '.join(s.operands) or '—')} | {result} |")
    if t.steps:
        st.markdown("\n".join(steps))
    st.caption(
        f"Selection policy: {t.selection_policy.value.replace('_', ' ')} · formula v{plain(t.formula_version)} · "
        f"engine {plain(t.engine_version)} · definition {t.definition_hash[:12]} · calc key {c.calc_key[:12]} · "
        f"computed {fmt_et(t.computed_at)}"
    )
    for n, ref in enumerate(c.citations):
        _filing_line(ref, demo=demo, key=f"{key}-src-{n}")
    st.download_button(
        "Download trace (JSON)",
        data=c.model_dump_json(indent=2),
        file_name=f"trace-{c.metric_id}-{c.calc_key[:8]}.json",
        mime="application/json",
        icon=":material/download:",
        key=f"{key}-dl",
        on_click="ignore",
    )


def _filing_line(ref: FilingRef, *, demo: bool, key: str) -> None:
    st.markdown(
        f"{badges.form_badge(ref.form)} filed {fmt_date(ref.filing_date)} · period "
        f"{fmt_date(ref.report_date)} · {code(ref.accession_number)}"
    )
    sec_links(
        ref.sec_primary_document_url,
        ref.sec_filing_index_url,
        accession=ref.accession_number,
        archive_cik=ref.archive_cik,  # no fallback to the fact issuer's CIK (co-registrant filings)
        demo=demo,
        key=key,
    )


# ------------------------------------------------------------------------------------------ freshness
def render_freshness(items: list[IssuerFreshness], key: str) -> None:
    if not items:
        return
    st.markdown("### Data freshness")
    lines = []
    for f in items:
        stale = " :orange-badge[Stale]" if f.is_stale else ""
        latest = f"latest {plain(f.latest_filing_form or '—')} filed {fmt_date(f.latest_filing_date)}"
        lines.append(
            f"- **{plain(f.issuer.name, 50)}** — {latest} · availability last confirmed "
            f"{fmt_et(f.last_success_at)}{stale}"
        )
    st.markdown("\n".join(lines))
