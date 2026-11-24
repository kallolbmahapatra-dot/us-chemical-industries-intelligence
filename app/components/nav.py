"""Page registry. Paths are relative to app/main.py (the Streamlit entry point)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PageDef:
    slug: str
    path: str
    title: str
    icon: str
    group: str
    in_rail: bool = True


PAGES: tuple[PageDef, ...] = (
    PageDef("research", "pages/3_research.py", "Research chat", ":material/forum:", "Research"),
    PageDef("history", "pages/7_history.py", "Session history", ":material/history:", "Research"),
    PageDef("catalogue", "pages/1_catalogue.py", "Company catalogue", ":material/apartment:", "Analysis"),
    PageDef("financials", "pages/4_financials.py", "Financial analysis", ":material/query_stats:", "Analysis"),
    PageDef("comparison", "pages/6_comparison.py", "Company comparison", ":material/compare_arrows:", "Analysis"),
    PageDef("sources", "pages/5_sources.py", "Sources & lineage", ":material/account_tree:", "Data"),
    PageDef("settings", "pages/8_settings.py", "Settings & status", ":material/tune:", "System"),
    PageDef("issuer", "pages/2_issuer.py", "Issuer details", ":material/domain:", "Analysis", in_rail=False),
)
BY_SLUG = {p.slug: p for p in PAGES}


def path(slug: str) -> str:
    return BY_SLUG[slug].path
