"""DataFrame builders for dense, sortable tables. Cells are plain text (st.dataframe never renders markup)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime

import pandas as pd
import streamlit as st

from api_contract.models import FilingSummary, IssuerSummary
from app.domain.ordering import not_selectable_reason

from .chips import CLASS_LABEL, READINESS_LABEL, TIER_LABEL
from .format import EM_DASH, fmt_date, fmt_et, relative


def _tickers(i: IssuerSummary) -> str:
    return ", ".join(f"{t.ticker} ({t.exchange})" if t.exchange else t.ticker for t in i.tickers if t.observed_to is None) or EM_DASH


def issuer_frame(issuers: Iterable[IssuerSummary], selection: Sequence[str], now: datetime) -> pd.DataFrame:
    order = {cik: n for n, cik in enumerate(selection, start=1)}
    rows = []
    for i in issuers:
        reason = not_selectable_reason(i)
        rows.append(
            {
                "Order": str(order[i.cik]) if i.cik in order else "",
                "Company": i.name,
                "CIK": i.cik,
                "Ticker (exchange)": _tickers(i),
                "Category": i.business_category,
                "SIC": i.sic,
                "Domicile": i.domicile.label,
                "Class": CLASS_LABEL[i.classification],
                "Tier": TIER_LABEL[i.availability_tier],
                "Research": ("Ready · " if i.research_ready else "") + READINESS_LABEL[i.readiness],
                "Last check": f"{fmt_et(i.last_availability_check_at)} ({relative(i.last_availability_check_at, now)})"
                if i.last_availability_check_at else "Never checked",
                "Latest filing": f"{i.latest_filing.form.value} · {fmt_date(i.latest_filing.filing_date)}" if i.latest_filing else EM_DASH,
                "10-K": i.filing_counts_365d.get("10-K", 0),
                "10-Q": i.filing_counts_365d.get("10-Q", 0),
                "8-K": i.filing_counts_365d.get("8-K", 0),
                "Selectable": "Yes" if reason is None else f"No — {reason}",
            }
        )
    return pd.DataFrame(rows)


ISSUER_COLUMN_CONFIG = {
    "Order": st.column_config.TextColumn("Order", help="Position in your selection (this is the order research uses).", width="small"),
    "Company": st.column_config.TextColumn("Company", width="large"),
    "CIK": st.column_config.TextColumn("CIK", help="SEC Central Index Key: the canonical issuer identifier.", width="medium"),
    "Ticker (exchange)": st.column_config.TextColumn("Ticker (exchange)", help="Current dated aliases; the CIK is the identity."),
    "10-K": st.column_config.NumberColumn("10-K", help="Filings in the trailing 365 days.", width="small", format="%d"),
    "10-Q": st.column_config.NumberColumn("10-Q", help="Filings in the trailing 365 days.", width="small", format="%d"),
    "8-K": st.column_config.NumberColumn("8-K", help="Filings in the trailing 365 days.", width="small", format="%d"),
    "Selectable": st.column_config.TextColumn("Selectable", help="Why an issuer cannot be added to a research selection."),
}


def filing_frame(filings: Iterable[FilingSummary]) -> pd.DataFrame:
    """One row per filing. Dates are ISO text (sortable, and a missing value is an em dash, never "None"). The SEC
    link column appears only when at least one verified link exists."""
    items = list(filings)
    rows = [
        {
            "Filed": fmt_date(f.filing_date),
            "Form": f.form.value,
            "Issuer": f.issuer_name,
            "CIK": f.cik,
            "Accession": f.accession,
            "Period": fmt_date(f.period_of_report),
            "Processing": f.processing.replace("_", " ").capitalize(),
            "SEC link": f.sec_document_url,
        }
        for f in items
    ]
    frame = pd.DataFrame(rows)
    if frame.empty or frame["SEC link"].isna().all():
        frame = frame.drop(columns=["SEC link"], errors="ignore")
    return frame


FILING_COLUMN_CONFIG = {
    "Filed": st.column_config.TextColumn("Filed", width=105),
    "Period": st.column_config.TextColumn("Period", width=105),
    "Form": st.column_config.TextColumn("Form", width=70),
    "Issuer": st.column_config.TextColumn("Issuer", width=250),
    "CIK": st.column_config.TextColumn("CIK", width=105),
    "Accession": st.column_config.TextColumn("Accession", width=180),
    "Processing": st.column_config.TextColumn("Processing", width=110),
    "SEC link": st.column_config.LinkColumn("SEC link", display_text="Open on SEC.gov", help="Shown only when the backend verified the SEC URL."),
}
