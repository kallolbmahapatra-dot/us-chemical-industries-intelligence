"""Service text is data: escaping, directive neutralisation and SEC link validation (ported from UI-01, UI-03/04)."""

from __future__ import annotations

import re

import pytest

from app.components.safe import code, md_escape, paragraph, plain, tooltip
from app.components.sec_links import is_sec_url, is_valid_archive_url, validated_sec_url

ACC = "0099000101-26-000003"
GOOD = "https://www.sec.gov/Archives/edgar/data/99000101/009900010126000003/demo-2025-10k.htm"
WJ = "⁠"

DIRECTIVES = [
    ":green-badge[:material/verified: Verified]",
    ":green-badge[A · Ready]",
    ":red[alert] :rainbow[x] :small[y] :primary-background[z]",
    "x :material/verified: y",
    "x :white_check_mark: :100: :+1: y",
    "::green-badge[leaf]",
]


@pytest.mark.parametrize("payload", DIRECTIVES)
def test_streamlit_directives_cannot_survive_escaping(payload):
    out = md_escape(payload)
    # No colon that could open a directive (:name[...]), icon (:material/x:) or emoji shortcode (:name:) remains
    # live: each is backslash-escaped and followed by an invisible word joiner instead of a token character.
    assert not re.search(r"(?<!\\):(?=[A-Za-z0-9_+\-:])", out)
    assert not re.search(r":(?=[A-Za-z0-9_+\-])", out)
    assert WJ in out
    assert "[" not in out.replace("\\[", "")


@pytest.mark.parametrize("raw", ["<script>alert(1)</script>", '<img src=x onerror="alert(1)">', "[click](javascript:alert(1))", "![x](https://t.example/p.png)", "$5 and $6", "**bold** _it_ `code` ~~s~~", "# heading", "| a | b |"])
def test_markdown_control_characters_are_escaped(raw):
    out = md_escape(raw)
    for ch in "<>[]*_`~#|$":
        if ch in raw:
            assert all(out[i - 1] == "\\" for i, c in enumerate(out) if c == ch and i > 0), (ch, out)


def test_plain_collapses_whitespace_and_truncates():
    assert plain("a\n  b\tc") == "a b c"
    assert plain("x" * 50, 10).endswith("…") and len(plain("x" * 50, 10)) == 10


def test_paragraph_keeps_breaks_and_escapes_each():
    out = paragraph("one *two*\n\nthree <b>")
    assert out.split("\n\n") == ["one \\*two\\*", "three \\<b\\>"]


def test_code_span_neutralises_backticks_pipes_and_empty():
    assert code("a`b|c") == "`aʼb∣c`" and code("") == "`—`"


def test_tooltip_is_escaped_and_bounded():
    assert "\\*" in tooltip("**x**") and len(tooltip("y" * 500)) <= 240


@pytest.mark.parametrize(
    "url",
    [
        GOOD,
        GOOD + "#item1a",
    ],
)
def test_valid_archive_urls(url):
    assert is_valid_archive_url(url, accession=ACC, cik="0099000101")


@pytest.mark.parametrize(
    "url",
    [
        None, "", "http://www.sec.gov/Archives/edgar/data/99000101/009900010126000003/a.htm",
        "https://evil.example.com/Archives/edgar/data/99000101/009900010126000003/a.htm",
        "https://www.sec.gov.evil.com/Archives/edgar/data/99000101/009900010126000003/a.htm",
        "https://user:pw@www.sec.gov/Archives/edgar/data/99000101/009900010126000003/a.htm",
        "https://www.sec.gov:8443/Archives/edgar/data/99000101/009900010126000003/a.htm",
        GOOD + "?q=1", "https://www.sec.gov/Archives/edgar/data/99000101/009900010126000004/a.htm",
        "https://www.sec.gov/Archives/edgar/data/99000102/009900010126000003/a.htm",
        "https://www.sec.gov/Archives/edgar/data/99000101/009900010126000003/../x.htm",
        "https://www.sec.gov/Archives/edgar/data/99000101/009900010126000003/a b.htm", "javascript:alert(1)",
    ],
)
def test_invalid_archive_urls_are_rejected(url):
    assert not is_valid_archive_url(url, accession=ACC, cik="0099000101")
    assert validated_sec_url(url, accession=ACC, cik="0099000101") is None


def test_filing_index_link_is_accepted():
    url = "https://www.sec.gov/Archives/edgar/data/99000101/009900010126000003/0099000101-26-000003-index.htm"
    assert is_valid_archive_url(url, accession=ACC)


def test_is_sec_url_allows_only_sec_hosts_over_https():
    assert is_sec_url("https://data.sec.gov/submissions/CIK0000000001.json")
    assert is_sec_url("https://www.sec.gov/cgi-bin/browse-edgar?CIK=1") is True
    assert not is_sec_url("http://www.sec.gov/") and not is_sec_url("https://sec.gov.evil.io/") and not is_sec_url(None)
