"""Regression guards for audited UI defects: contrast, mobile layout, overflow, focus and accessible names."""

from __future__ import annotations

import ast
import re

import pytest

from tests.conftest import REPO_ROOT

THEME = REPO_ROOT / "app" / "theme"
TOKENS = (THEME / "tokens.css").read_text(encoding="utf-8")
BASE = (THEME / "base.css").read_text(encoding="utf-8")
COMPONENTS = (THEME / "components.css").read_text(encoding="utf-8")

# Light surfaces text sits on: canvas, white glass, accent glass, and the warning / error / info tints.
SURFACES = ["#F7F5FA", "#FFFFFF", "#F1EEFB", "#FDF6EA", "#F9EDEE", "#EEF0F8"]


def _token(name: str) -> str:
    m = re.search(rf"--{name}:\s*(#[0-9A-Fa-f]{{6}})", TOKENS)
    assert m, name
    return m.group(1)


def _luminance(hex_colour: str) -> float:
    r, g, b = (int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5))

    def channel(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.parametrize(
    "token",
    [
        "cii-ink",
        "cii-ink-2",
        "cii-muted",
        "cii-faint",
        "cii-violet-text",
        "cii-indigo",
        "cii-indigo-ink",
        "cii-success",
        "cii-warning",
        "cii-error",
        "cii-info",
    ],
)
def test_text_tokens_meet_wcag_aa(token):
    colour = _token(token)
    worst = min(contrast(colour, s) for s in SURFACES)
    assert worst >= 4.5, f"{token} {colour} only reaches {worst:.2f}:1"


def test_small_violet_text_uses_the_accessible_token():
    eyebrow = COMPONENTS.split('[class*="st-key-cii-eyebrow"] p {', 1)[1].split("}", 1)[0]
    assert "var(--cii-violet-text)" in eyebrow


def test_caption_code_colour_is_overridden():
    assert '[data-testid="stCaptionContainer"] code' in BASE


def test_main_area_keeps_streamlit_mobile_overlay_positioning():
    # Overriding stMain's position turned the mobile drawer into a squeeze (main shrank to ~109 px).
    assert not re.search(r'\[data-testid="stMain"\]\s*\{[^}]*position', BASE + COMPONENTS)
    assert ".stApp::before" not in BASE + COMPONENTS


def test_tables_shrink_instead_of_creating_unfocusable_scroll_regions():
    css = BASE + COMPONENTS
    assert "overflow-wrap: anywhere" in css
    assert not re.search(r"table\s*\{[^}]*overflow-x:\s*auto", css)


def test_segmented_controls_wrap_on_narrow_widths():
    assert re.search(r'\[data-testid="stButtonGroup"\] > div:not\(\[data-testid\]\) \{[^}]*flex-wrap: wrap', BASE)


def test_focusable_main_region_has_a_visible_focus_indicator():
    assert '[data-testid="stMain"]:focus-visible' in BASE


def test_no_opacity_dimming_of_text_chips():
    skip_rule = COMPONENTS.split('[class*="st-key-cii-step-skip"]', 1)[1].split("}", 1)[0]
    assert "opacity" not in skip_rule


def _button_calls():
    for path in sorted((REPO_ROOT / "app").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in {"button", "popover", "download_button", "link_button"}
            ):
                yield path, node


def test_every_button_has_a_non_empty_text_label():
    """Icon-only buttons announced as 'close icon' were an audited defect: labels must carry the meaning."""
    found = 0
    for path, call in _button_calls():
        found += 1
        assert call.args, f"{path.name}:{call.lineno} button without a label"
        label = call.args[0]
        if isinstance(label, ast.Constant):
            assert isinstance(label.value, str) and label.value.strip(), f"{path.name}:{call.lineno} empty label"
    assert found > 20


def test_icon_button_styles_hide_label_visually_but_keep_it_accessible():
    block = COMPONENTS.split('[class*="st-key-cii-iconbtn-"] button [data-testid="stMarkdownContainer"] {', 1)[1]
    block = block.split("}", 1)[0]
    assert "clip: rect(0 0 0 0)" in block and "display: none" not in block
    assert 'content: "close" / "";' in COMPONENTS  # icon glyph excluded from the accessible name
