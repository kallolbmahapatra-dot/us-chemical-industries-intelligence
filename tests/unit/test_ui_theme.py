"""Theme guards: WCAG contrast of every text token, chart mark contrast, reduced motion and visible focus."""

from __future__ import annotations

import re

import pytest

from app.components import charts
from tests.ui_support import REPO_ROOT

THEME = REPO_ROOT / "app" / "theme"
TOKENS = (THEME / "tokens.css").read_text(encoding="utf-8")
BASE = (THEME / "base.css").read_text(encoding="utf-8")
COMPONENTS = (THEME / "components.css").read_text(encoding="utf-8")


def token(name: str) -> str:
    m = re.search(rf"--{name}:\s*(#[0-9A-Fa-f]{{6}})", TOKENS)
    assert m, name
    return m.group(1)


def luminance(h: str) -> float:
    r, g, b = (int(h[i : i + 2], 16) / 255 for i in (1, 3, 5))

    def ch(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


LIGHT_SURFACES = ["cii-page", "cii-surface", "cii-surface-2", "cii-accent-tint", "cii-warning-tint", "cii-error-tint", "cii-success-tint", "cii-demo-tint", "cii-cached-tint"]


@pytest.mark.parametrize("name", ["cii-ink", "cii-ink-2", "cii-muted", "cii-faint", "cii-accent", "cii-accent-ink"])
def test_text_inks_meet_wcag_aa_on_every_light_surface(name):
    worst = min(contrast(token(name), token(s)) for s in LIGHT_SURFACES)
    assert worst >= 4.5, f"{name} only reaches {worst:.2f}:1"


@pytest.mark.parametrize(
    ("ink", "tint"),
    [("cii-success", "cii-success-tint"), ("cii-warning", "cii-warning-tint"), ("cii-error", "cii-error-tint"), ("cii-info", "cii-info-tint"), ("cii-demo", "cii-demo-tint"), ("cii-cached", "cii-cached-tint")],
)
def test_status_text_meets_aa_on_its_own_tint_and_on_white(ink, tint):
    assert contrast(token(ink), token(tint)) >= 4.5 and contrast(token(ink), token("cii-surface")) >= 4.5


def test_sidebar_text_meets_aa_on_navy():
    for fg in ("#e6edf6", "#b4c2d4", "#9fb2c9"):
        assert contrast(fg, token("cii-navy")) >= 4.5, fg


def test_chart_marks_meet_the_three_to_one_graphics_contrast():
    assert contrast(charts.SERIES, charts.SURFACE) >= 3.0
    assert contrast(token("cii-series"), token("cii-surface")) >= 3.0
    assert charts.SERIES.lower() == token("cii-series").lower()  # one blue everywhere
    assert contrast(charts.INK, charts.SURFACE) >= 7 and contrast(charts.MUTED, charts.SURFACE) >= 4.5


def test_charts_use_one_hue_for_magnitude_and_gray_for_context():
    assert {charts.SERIES, charts.GRAY} == {"#257de0", "#b8bfc9"}


def test_focus_is_always_visible_and_motion_can_be_reduced():
    assert ":focus-visible" in BASE and "outline: 2px solid" in BASE
    assert "prefers-reduced-motion: reduce" in COMPONENTS


def test_every_evidence_class_has_a_distinct_text_label_style():
    for kind in ("fact", "calculation", "interpretation", "missing_evidence", "contradiction", "unverified"):
        assert f".cii-block-{kind}" in COMPONENTS
    # the interpretation rule is dashed and the unverified rule dotted, so the classes differ by more than colour
    assert re.search(r"\.cii-block-interpretation \{[^}]*dashed", COMPONENTS)
    assert re.search(r"\.cii-block-unverified \{[^}]*dotted", COMPONENTS)


def test_tablet_breakpoint_exists():
    assert "@media (max-width: 1100px)" in COMPONENTS
    tablet = COMPONENTS[COMPONENTS.index("@media (max-width: 1100px)") : COMPONENTS.index("@media (prefers-reduced-motion")]
    assert ".st-key-cii-chat-toolbar" in tablet  # the chat toolbar stacks before it can run out of room


def test_every_chip_kind_keeps_its_own_ink_inside_the_sidebar():
    # Regression: the sidebar turns all of its text light ('[stSidebar] *'), and that rule outranks '.cii-chip-KIND'.
    # Only the demo chip restated its ink, so the 'Live data' chip rendered near-white on a pale green tint.
    kinds = set(re.findall(r"^\.cii-chip-([a-z]+) \{", COMPONENTS, flags=re.MULTILINE))
    assert {"demo", "live", "cached", "stale", "unavailable", "ok", "warn", "bad", "info", "neutral"} <= kinds
    inks: dict[str, str] = {}
    for selectors, ink in re.findall(r'^((?:\[data-testid="stSidebar"\] \.cii-chip-[a-z]+(?:, )?)+) \{ color: var\(--(cii-[a-z0-9-]+)\); \}', BASE, flags=re.MULTILINE):
        for kind in re.findall(r"\.cii-chip-([a-z]+)", selectors):
            inks[kind] = ink
    assert set(inks) == kinds, kinds - set(inks)
    # the chip itself must not inherit the rail's light text any more
    assert '[data-testid="stSidebar"] .cii-chip,' not in BASE
    tints = {k: m for k, m in re.findall(r"^\.cii-chip-([a-z]+) \{ background: var\(--(cii-[a-z0-9-]+)\)", COMPONENTS, flags=re.MULTILINE)}
    for kind, ink in inks.items():
        assert contrast(token(ink), token(tints[kind])) >= 4.5, (kind, ink, tints[kind])
        assert contrast("#e6edf6", token(tints[kind])) < 2, kind  # why inheriting the rail's text colour was unreadable


def test_phone_breakpoint_covers_the_layout_the_chat_and_touch():
    phone = COMPONENTS[COMPONENTS.index("@media (max-width: 640px)") :]
    for needle in (
        'stBottomBlockContainer',  # the pinned composer gets phone gutters and the home-indicator inset
        "env(safe-area-inset-bottom)",
        "font-size: 16px !important",  # a focused field under 16px makes iOS zoom the page
        "min-height: 44px",  # touch targets, in pixels: the 15px base font makes 2.75rem only 41px
        '[class*="st-key-cii-tiles-"]',  # both dashboard tile rows: the universe and the tiers
        ".cii-chip { white-space: normal",
    ):
        assert needle in phone, needle


def test_the_chat_column_and_visitor_bubble_are_styled_by_code_owned_keys():
    assert '[data-testid="stMainBlockContainer"]:has(.st-key-cii-chat)' in COMPONENTS
    assert '[class*="st-key-cii-msg-user-"] [data-testid="stChatMessage"] { flex-direction: row-reverse; }' in COMPONENTS
    # white text on the accent bubble
    assert contrast("#ffffff", token("cii-accent")) >= 4.5


def test_captions_are_forced_to_an_aa_ink_over_streamlits_dimmed_default():
    # axe-core measured Streamlit's own caption colour at about 2.5:1; the stylesheet must override it, with !important
    # because Streamlit sets the colour on the inner paragraph.
    assert re.search(r'\[data-testid="stCaptionContainer"\] p \{ color: var\(--cii-muted\) !important; opacity: 1 !important', BASE)
    assert re.search(r'stSidebar"\] \[data-testid="stCaptionContainer"\] p \{ color: #b4c2d4 !important', BASE)
    assert contrast(token("cii-muted"), token("cii-surface")) >= 4.5 and contrast(token("cii-muted"), token("cii-page")) >= 4.5


def test_native_alert_text_uses_the_aa_ink():
    assert re.search(r'\[data-testid="stAlert"\] p[^{]*\{ color: var\(--cii-ink\) !important', BASE)
    assert contrast(token("cii-ink"), "#dff1e9") >= 7 and contrast(token("cii-ink"), "#fff8e1") >= 7
