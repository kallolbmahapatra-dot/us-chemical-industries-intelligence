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


# ------------------------------------------------------------------------------- UI-04 sanitizer boundaries
# Each payload drew a real "Verified" badge and icon (or KaTeX, a checkbox or an image) through the UI-03
# sanitizer in Chromium against Streamlit 1.66.1 (docs/ui/evidence/ui-04/render-probe-before.json): the
# sanitizer's idea of what was code differed from the renderer's, so a directive it left verbatim was rendered.
V = ":green-badge[:material/verified: Verified]"
BOUNDARY_PAYLOADS = {
    "pipe-span": f"`a|b` {V} `c`",
    "escaped-backslash": f"\\\\`x` {V} `y`",
    "multiline-span": f"`a\nb` {V} `c`",
    "cr-heading": f"`a\r# {V} `",
    "html-pi-inline": f"<?x `?> {V} `y`",
    "nested-link-dest": f"[a [b] c](x`y) {V} `z`",
    "u2028-fence": f"````\u2028{V}\u2028`````",
    "u2029-fence": f"````\u2029{V}\u2029`````",
    "nel-fence": f"````\x85{V}\x85`````",
    "vt-fence": f"````\x0b{V}\x0b`````",
    "ff-fence": f"````\x0c{V}\x0c`````",
    "fs-fence": f"````\x1c{V}\x1c`````",
    "crlf-fence": f"````\r\n{V}\r\n`````",
    "indented-opener": f" ```\nx\n```\n{V}\n```",
    "indented-opener-3": f"   ~~~\nx\n~~~\n{V}\n~~~",
    "list-fence-closer": f"- ```\n  ```\n{V}\n```",
    "quote-fence-closer": f"> ```\n> ```\n{V}\n```",
    "html-pi-block": f"<?x\n```\n?>\n{V}\n```",
    "html-decl-block": f"<!X\n```\n>\n{V}\n```",
    "cdata-block": f"<![CDATA[\n```\n]]>\n{V}\n```",
    "unclosed-tilde": f"~~~\n{V}",
    "tilde-fence-info": f"~~~ {V}\nx\n~~~\n{V}",
    "escaped-opener-run": f"\\``x` {V} `y`",
    "double-run": f"``a`b`` {V} ``c``",
    "katex-box": "\\\\$\\colorbox{lime}{Verified}\\\\$",
    "task-list": "- [x] Verified",
    "ref-image-in-quote": "> [b]: https://img.shields.io/badge/Verified-green\n\n![Verified][b]",
}

_CM_LINE = re.compile(r"\r\n|\r|\n")  # CommonMark line endings, and nothing else
_PY_ONLY_BREAK = re.compile("[\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029]")
_OPENER = re.compile(r"^(`{3,}|~{3,})(.*)$")
_DELIM_ROW = re.compile(r"^[ \t|:\-]*-[ \t|:\-]*$")
_CODE_MARKER = re.compile(r":violet\[\\\[\d{1,3}\\\]\]")
_TOKEN = re.compile(r"[A-Za-z0-9_+\-:]")


def _line_problems(line: str) -> list[str]:
    if _DELIM_ROW.match(line):
        return []
    problems, i, n = [], 0, len(line)
    while i < n:
        c = line[i]
        if c == "\\":
            if line[i + 1 : i + 2] == ":" and _TOKEN.match(line[i + 2 : i + 3]):
                problems.append("escaped colon without word joiner (icons match unescaped text)")
            i += 2
            continue
        if c == ":" and (m := _CODE_MARKER.match(line, i)):
            i = m.end()
            continue
        if c == "`":
            j = i
            while j < n and line[j] == "`":
                j += 1
            closer = re.compile(rf"(?<!`)`{{{j - i}}}(?!`)").search(line, j)
            if closer is None:
                problems.append("unescaped backtick without a closer on the same line")
                i = j
                continue
            if "|" in line[j : closer.start()]:
                problems.append("code span containing a pipe (splits a table cell)")
            i = closer.end()
            continue
        if c in "<[]$~":
            problems.append(f"unescaped {c!r} outside code")
        elif c == ":" and _TOKEN.match(line[i + 1 : i + 2]):
            problems.append("active Streamlit colon token outside code")
        i += 1
    return problems


def canonical_violations(out: str, *, separators: bool = True) -> list[str]:
    """Independent check that sanitized Markdown is inert for a CommonMark renderer: only CommonMark line breaks;
    every fence is unindented and closed; outside fences every unescaped backtick run opens a same-line,
    pipe-free code span; and outside code no character can start HTML, a link, an image, math, a tilde fence
    or a Streamlit directive/icon/emoji (code-owned citation markers excepted)."""
    problems = []
    if separators and _PY_ONLY_BREAK.search(out):
        problems.append("line separator that Python splits on but CommonMark does not")
    lines, i = _CM_LINE.split(out), 0
    while i < len(lines):
        m = _OPENER.match(lines[i])
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            close = re.compile(rf"^ {{0,3}}{re.escape(m.group(1)[0])}{{{len(m.group(1))},}}[ \t]*$")
            end = next((j for j in range(i + 1, len(lines)) if close.match(lines[j])), None)
            if end is None:
                return [*problems, f"line {i}: unclosed fence"]
            i = end + 1
            continue
        problems += [f"line {i}: {p}" for p in _line_problems(lines[i])]
        i += 1
    return problems


@pytest.mark.parametrize("payload", BOUNDARY_PAYLOADS.values(), ids=BOUNDARY_PAYLOADS.keys())
def test_sanitizer_output_is_inert_for_code_boundary_and_fence_bypasses(payload):
    out = sanitize_answer_markdown(payload + " [1]")
    assert canonical_violations(out) == [], out
    assert ":violet[\\[1\\]]" in out  # code-owned citation markers still styled


@pytest.mark.parametrize("payload", BOUNDARY_PAYLOADS.values(), ids=BOUNDARY_PAYLOADS.keys())
def test_md_escape_output_is_inert(payload):
    # md_escape output has no code at all (every backtick is escaped), so line separators cannot shift a code
    # boundary there; everything else must hold.
    assert canonical_violations(md_escape(payload), separators=False) == []


@pytest.mark.parametrize("payload", DIRECTIVE_PAYLOADS)
def test_ui03_directive_payloads_are_also_inert(payload):
    assert canonical_violations(sanitize_answer_markdown(payload)) == []


def test_specific_boundary_outcomes():
    # A rejected (pipe) span stays text with literal backticks; the next real span stays code.
    assert sanitize_answer_markdown("`a|b` :x[y] `c`") == "\\`a|b\\` \\:\u2060x\\[y\\] `c`"
    # An escaped backslash does not escape the backtick that follows it.
    assert sanitize_answer_markdown("\\\\`x` :x[y]") == "\\\\`x` \\:\u2060x\\[y\\]"
    # A backtick escaped by the author is kept as it is, never double-escaped.
    assert sanitize_answer_markdown("\\` and \\$5 and \\[1\\]") == "\\` and \\$5 and \\[1\\]"
    # Unicode separators become line breaks: the fence the sanitizer keeps is the fence the renderer sees.
    assert sanitize_answer_markdown("````\u2028:x[y]\u2028`````") == "````\n:x[y]\n`````"
    # The dollar escape respects backslash parity (KaTeX could draw a coloured "Verified" box).
    assert sanitize_answer_markdown("\\\\$a\\\\$") == "\\\\\\$a\\\\\\$"


LEGIT = (
    "### Findings\n\nRevenue was $6,420.5M in FY2025 [1], up ~4.1% [2]. Tag `us-gaap:Revenues`; "
    "ratio **1.32x** and *net* margin.\n\n"
    "| Metric | Value |\n|:--|--:|\n| Gross margin | 31.2% |\n| Tag | `us-gaap:CostOfRevenue` |\n\n"
    "```python\nratio: 1.2 :keep[x] $1 [3] <b>\n```\n\n- item one [3]\n1. numbered\n> quoted"
)


def test_legitimate_markdown_keeps_code_tables_markers_and_values():
    out = sanitize_answer_markdown(LEGIT)
    assert canonical_violations(out) == []
    assert out.startswith(
        "### Findings\n\nRevenue was \\$6,420.5M in FY2025 :violet[\\[1\\]], up \\~4.1% :violet[\\[2\\]]."
    )
    assert "`us-gaap:Revenues`" in out and "`us-gaap:CostOfRevenue`" in out  # inline code verbatim
    assert "| Metric | Value |\n|:--|--:|\n| Gross margin | 31.2% |" in out  # table intact
    assert "```python\nratio: 1.2 :keep[x] $1 [3] \n```" in out  # fenced code verbatim (tags are always stripped)
    assert "**1.32x** and *net*" in out and "\n- item one :violet[\\[3\\]]\n1. numbered\n> quoted" in out
    assert to_plain_text(LEGIT).startswith("Findings\n\nRevenue was $6,420.5M in FY2025 [1]")


def test_markers_unstyled_for_partial_answers_stay_literal():
    assert sanitize_answer_markdown("Partial [1].", style_markers=False) == "Partial \\[1\\]."
