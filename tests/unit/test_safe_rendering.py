"""Safe rendering (J §1.5, K T-08): sanitization, escaping and SEC link validation."""

from __future__ import annotations

import re

import pytest

from app.components.safe import md_escape, sanitize_answer_markdown, to_plain_text, validated_sec_url
from cii.contracts.sec_links import is_valid_archive_url

ACC = "0099000101-26-000003"
GOOD = "https://www.sec.gov/Archives/edgar/data/99000101/009900010126000003/mrdp-20251231.htm"


@pytest.mark.parametrize(
    ("raw", "forbidden"),
    [
        ("<script>alert(1)</script>Hello", "<script"),
        ('<img src=x onerror="alert(1)">', "<img"),
        ("[click](javascript:alert(1))", "javascript:"),
        ("[report](https://evil.example.com)", "evil.example.com)"),
        ("![x](https://tracker.example.com/p.png)", "tracker"),
        ("see https://evil.example.com now", "https://evil"),
        ("[1]: https://evil.example.com", "evil"),
        ("<https://evil.example.com>", "evil"),
    ],
)
def test_sanitizer_neutralizes_html_links_and_images(raw, forbidden):
    out = sanitize_answer_markdown(raw)
    assert forbidden not in out


def test_sanitizer_keeps_text_escapes_math_and_styles_markers():
    out = sanitize_answer_markdown("Revenue was $5 and $6 [1]. Escaped \\$7 stays.")
    assert "\\$5" in out and "\\$6" in out and "\\$7" in out and "\\\\$7" not in out
    assert ":violet[\\[1\\]]" in out


# UI-03 / UI-DEF-02: Streamlit's own Markdown extensions. Each payload rendered a real badge, colour, icon or
# emoji in Chromium (Streamlit 1.66.1) before the fix — e.g. a look-alike of the code-owned "Verified" badge.
DIRECTIVE_PAYLOADS = [
    ":green-badge[:material/verified: Verified]",
    ":green-badge[A · Ready]",
    ":violet-badge[:material/science: Synthetic demo]",
    ":red[alert] :rainbow[x] :small[y] :primary-background[z]",
    "x :material/verified: y",
    "x :white_check_mark: :100: :+1: :-1: y",
    "::green-badge[leaf]",
    ":::note\ncontainer\n:::",
    "\\:green-badge[pre-escaped colon] \\:material/verified\\:",
    # pseudo code spans that CommonMark does not treat as code must not shield a directive
    "` \n\n:green-badge[V]\n\n `",
    "| a | b |\n|---|---|\n| `a | :green-badge[V]` | 2 |",
    "```\nunclosed fence :green-badge[V]",
]
_MARKER_STYLE = re.compile(r":violet\[\\\[\d{1,3}\\\]\]")
_ACTIVE_COLON = re.compile(r":(?=[A-Za-z0-9_+\-:])")  # neutralized colons are followed by U+2060


def _active_tokens(rendered: str) -> list[str]:
    return _ACTIVE_COLON.findall(_MARKER_STYLE.sub("", rendered))


@pytest.mark.parametrize("payload", DIRECTIVE_PAYLOADS)
def test_sanitizer_neutralizes_streamlit_directives_icons_and_emoji(payload):
    out = sanitize_answer_markdown(payload + " [1]")
    assert _active_tokens(out) == [], out
    assert ":violet[\\[1\\]]" in out  # citation markers are still styled by code
    visible = out.replace("\u2060", "").replace("\\:", ":")
    for word in ("Verified", "Ready", "Synthetic demo", "alert", "leaf", "container", "V"):
        if word in payload:
            assert word in visible  # neutralized, not deleted


def test_md_escape_neutralizes_streamlit_directives_icons_and_emoji():
    for payload in DIRECTIVE_PAYLOADS:
        assert _active_tokens(md_escape(payload)) == [], payload


def test_sanitizer_leaves_code_tables_and_plain_colons_readable():
    md = "Tag `us-gaap:Revenues` cost $5 [2].\n\n| a | b |\n|:--|--:|\n| 1 | 2 |\n\n```\n:keep[x] $1\n```\n"
    out = sanitize_answer_markdown(md)
    assert "`us-gaap:Revenues`" in out  # code spans render verbatim: no escapes inserted there
    assert "|:--|--:|" in out  # table alignment row intact
    assert "```\n:keep[x] $1\n```" in out  # closed fenced block verbatim
    assert "\\$5" in out and ":violet[\\[2\\]]" in out


def test_md_escape_blocks_markdown_injection():
    evil = "Acme [click](https://evil.example.com) **x** $y$ <b>"
    out = md_escape(evil)
    assert "[click]" not in out and "\\[click\\]" in out and "\\$y\\$" in out and "\\<b\\>" in out


def test_plain_text_copy_strips_markup():
    assert to_plain_text("### Findings\n- **Acme** \\$5") == "Findings\n- Acme $5"


@pytest.mark.parametrize(
    ("url", "ok"),
    [
        (GOOD, True),
        (GOOD + "#item-7", True),
        ("http://www.sec.gov/Archives/edgar/data/99000101/009900010126000003/mrdp-20251231.htm", False),
        ("https://sec.gov.evil.com/Archives/edgar/data/99000101/009900010126000003/a.htm", False),
        ("https://www.sec.gov/Archives/edgar/data/99000101/009900010126000004/mrdp-20251231.htm", False),
        ("https://www.sec.gov/Archives/edgar/data/99000101/009900010126000003/../../x.htm", False),
        ("https://www.sec.gov/Archives/edgar/data/99000101/009900010126000003/a.htm?x=1", False),
        ("https://user@www.sec.gov/Archives/edgar/data/99000101/009900010126000003/a.htm", False),
        ("javascript:alert(1)", False),
        (None, False),
    ],
)
def test_archive_url_validation(url, ok):
    assert is_valid_archive_url(url, accession=ACC) is ok


def test_archive_url_must_match_cik_when_given():
    assert is_valid_archive_url(GOOD, accession=ACC, cik="0099000101")
    assert not is_valid_archive_url(GOOD, accession=ACC, cik="0099000102")
    assert validated_sec_url(GOOD, accession=ACC, cik="0099000102") is None


def test_code_spans_are_not_backslash_escaped():
    from app.components.safe import code

    assert code("SIC_2821") == "`SIC_2821`"
    assert code("rev_t ÷ rev_prev − 1") == "`rev_t ÷ rev_prev − 1`"
    assert code("a`b|c\nd") == "`aʼb∣c d`"
