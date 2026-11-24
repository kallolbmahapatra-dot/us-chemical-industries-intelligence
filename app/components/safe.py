"""Safe rendering helpers (J §1.5, K T-08).

* Data-derived text is Markdown-escaped before it is placed in templates.
* Service-provided answer Markdown is sanitized: raw HTML, images, links, link reference definitions,
  auto-links, LaTeX delimiters and Streamlit's own Markdown extensions (colour/badge directives such as
  ``:green-badge[…]``, ``:material/…:`` icons and ``:emoji:`` shortcodes) are neutralized, so model or filing
  text can never draw a badge that looks like a code-owned trust badge ("Verified", "A · Ready",
  "Synthetic demo"). Links are only ever built by code from validated SEC URLs.
* `st.markdown` is always called with HTML disabled; no content-derived string reaches `st.html`.
"""

from __future__ import annotations

import re

from cii.contracts.sec_links import is_valid_archive_url

_MD_SPECIAL = re.compile(r"([\\`*_{}\[\]#+!|<>~$])")
_TAG = re.compile(r"</?[A-Za-z][^>]*>|<!--.*?-->", re.DOTALL)
_IMAGE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
_LINK = re.compile(r"(?<!\\)\[([^\]\n]*?)(?<!\\)\]\((?:[^()\s]|\([^()]*\))*(?:\s+\"[^\"]*\")?\)")
_REF_DEF = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*\S+.*$", re.MULTILINE)
_AUTOLINK = re.compile(r"(?i)\b(https?|ftp|mailto|javascript|data):")
_WWW = re.compile(r"(?i)\bwww\.")
_DOLLAR = re.compile(r"(?<!\\)\$")
_MARKER = re.compile(r"(?<![\\\w])\[(\d{1,3})\](?!\()")

# Streamlit extensions start with a colon: `:name[…]` (colour, badge, small, …), `::name` / `:::name` (leaf and
# container directives), `:material/icon:` and `:shortcode:` emoji. Verified in Chromium against Streamlit 1.66.1:
# a backslash before the colon stops directive parsing, but icons and emoji are matched on the unescaped text, so
# an invisible WORD JOINER (U+2060) is also inserted after the colon. Text stays visible and unchanged.
_WJ = "⁠"
_COLON_TOKEN = re.compile(r"(\\*):(?=[A-Za-z0-9_+\-:])")
_TABLE_DELIM = re.compile(r"^[ \t]*\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*$")
_FENCE_OPEN = re.compile(r"^(`{3,}|~{3,})(.*)$")
# Inline code spans are detected conservatively (a subset of what CommonMark treats as code): the opening run is
# not backslash-escaped and the content has no newline or pipe (a pipe can split a GFM table cell). Anything not
# certainly code is neutralized — at worst a backslash shows inside code, never an active directive.
_CODE_SPAN = re.compile(r"(?<![\\`])(`+)(?!`)([^\n|`](?:[^\n|]*?[^\n|`])?)\1(?!`)")


def _neutralize_colons(text: str) -> str:
    def repl(m: re.Match[str]) -> str:
        slashes = m.group(1)
        escaped = len(slashes) % 2 == 1  # an odd run of backslashes already escapes the colon
        return f"{slashes}{'' if escaped else chr(92)}:{_WJ}"

    return _COLON_TOKEN.sub(repl, text)


def neutralize_directives(text: str) -> str:
    """Make Streamlit colour/badge directives, icons and emoji shortcodes in non-code Markdown render literally.

    Table delimiter rows (``|:--|--:|``) are left intact; they cannot contain a directive.
    """
    lines = text.split("\n")
    return "\n".join(line if _TABLE_DELIM.match(line) else _neutralize_colons(line) for line in lines)


def _segments(md: str) -> list[tuple[bool, str]]:
    """Split Markdown into (is_code, text) parts: closed top-level fenced blocks and inline code spans."""
    out: list[tuple[bool, str]] = []

    def inline(text: str) -> None:
        pos = 0
        for m in _CODE_SPAN.finditer(text):
            if m.start() > pos:
                out.append((False, text[pos : m.start()]))
            out.append((True, m.group(0)))
            pos = m.end()
        if pos < len(text):
            out.append((False, text[pos:]))

    lines = md.splitlines(keepends=True)
    i, buf = 0, []
    while i < len(lines):
        m = _FENCE_OPEN.match(lines[i])  # only unindented fences: an indented one may belong to a container
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            char, size = m.group(1)[0], len(m.group(1))
            close = re.compile(r"^ {0,3}" + re.escape(char) + "{" + str(size) + r",}[ \t]*\r?\n?$")
            end = next((j for j in range(i + 1, len(lines)) if close.match(lines[j])), None)
            if end is not None:  # an unclosed fence is treated as text (neutralized), never as code
                inline("".join(buf))
                buf = []
                out.append((True, "".join(lines[i : end + 1])))
                i = end + 1
                continue
        buf.append(lines[i])
        i += 1
    inline("".join(buf))
    return out


def md_escape(text: object) -> str:
    """Escape Markdown control characters, `$` (LaTeX) and Streamlit directives, icons and emoji shortcodes."""
    return _neutralize_colons(_MD_SPECIAL.sub(r"\\\1", str(text)))


def code(text: object) -> str:
    """An inline code span for data (tags, accessions, formulas). Escapes are literal inside code spans, so the
    text is not Markdown-escaped; backticks, pipes (table cells) and newlines are neutralized instead."""
    s = " ".join(str(text).split()).replace("`", "ʼ").replace("|", "∣")
    return f"`{s or '—'}`"


def plain(text: object, limit: int | None = None) -> str:
    """Escape and optionally truncate a single-line value."""
    s = " ".join(str(text).split())
    if limit and len(s) > limit:
        s = s[: limit - 1].rstrip() + "…"
    return md_escape(s)


def sanitize_answer_markdown(md: str | None, *, style_markers: bool = True) -> str:
    """Neutralize anything in service/model Markdown that could render as HTML, a link, an image, math or a
    Streamlit badge, colour, icon or emoji. Citation markers ``[n]`` are then styled by code."""
    if not md:
        return ""
    s = _TAG.sub("", md)
    s = _IMAGE.sub(lambda m: m.group(1), s)
    s = _LINK.sub(lambda m: m.group(1), s)
    s = _REF_DEF.sub("", s)
    s = _AUTOLINK.sub(lambda m: m.group(1) + ":​", s)  # break auto-link detection
    s = _WWW.sub("www​.", s)
    parts = []
    for is_code, text in _segments(s):
        if not is_code:  # code is rendered verbatim by Streamlit: no math, directives or markers there
            text = neutralize_directives(_DOLLAR.sub(r"\\$", text))
            if style_markers:
                text = _MARKER.sub(lambda m: f":violet[\\[{m.group(1)}\\]]", text)
        parts.append(text)
    return "".join(parts)


def to_plain_text(md: str | None) -> str:
    """A copyable plain-text version of an answer (Markdown escapes removed)."""
    if not md:
        return ""
    s = _TAG.sub("", md).replace(_WJ, "")
    s = re.sub(r"\\([\\`*_{}\[\]()#+\-.!|<>~$:])", r"\1", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    s = re.sub(r"^#{1,6}\s*", "", s, flags=re.MULTILINE)
    return s.strip()


def validated_sec_url(url: str | None, *, accession: str | None, cik: str | None = None) -> str | None:
    """Return `url` only if it is a structurally valid SEC Archive URL for this accession (and CIK)."""
    return url if is_valid_archive_url(url, accession=accession, cik=cik) else None
