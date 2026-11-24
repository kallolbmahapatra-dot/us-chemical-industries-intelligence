"""Safe rendering helpers (J §1.5, K T-08).

* Data-derived text is Markdown-escaped before it is placed in templates.
* Service-provided answer Markdown is sanitized: raw HTML, images, links, link reference definitions,
  auto-links, LaTeX delimiters and Streamlit's own Markdown extensions (colour/badge directives such as
  ``:green-badge[…]``, ``:material/…:`` icons and ``:emoji:`` shortcodes) are neutralized, so model or filing
  text can never draw a badge that looks like a code-owned trust badge ("Verified", "A · Ready",
  "Synthetic demo"). Links are only ever built by code from validated SEC URLs.
* Code in answer Markdown is kept verbatim, so the sanitizer's split between code and text must be the
  renderer's (UI-04): line separators are normalized first, only unindented closed fences and same-line,
  pipe-free code spans count as code, and every other character that could start a code span, HTML, a link,
  math or a fence is escaped, so the renderer has no other way to pair delimiters.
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
_MARKER_AT = re.compile(r"\[(\d{1,3})\](?!\()")
_WORD = re.compile(r"\w")

# Streamlit extensions start with a colon: `:name[…]` (colour, badge, small, …), `::name` / `:::name` (leaf and
# container directives), `:material/icon:` and `:shortcode:` emoji. Verified in Chromium against Streamlit 1.66.1:
# a backslash before the colon stops directive parsing, but icons and emoji are matched on the unescaped text, so
# an invisible WORD JOINER (U+2060) is also inserted after the colon. Text stays visible and unchanged.
_WJ = "⁠"
_COLON_TOKEN = re.compile(r"(\\*):(?=[A-Za-z0-9_+\-:])")
_TOKEN_CHAR = re.compile(r"[A-Za-z0-9_+\-:]")
_TABLE_DELIM = re.compile(r"^[ \t]*\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*$")
_FENCE_OPEN = re.compile(r"^(`{3,}|~{3,})(.*)$")
_TICKS = re.compile(r"`+")
# Characters escaped in answer text outside code (UI-04). Each one can start a construct that consumes a backtick
# or a line and so make the renderer pair code delimiters differently from this module: a code span (`), inline
# HTML / autolinks / HTML blocks (<), links, link definitions, images and task-list boxes ([ ]), math ($) and tilde
# fences (~). Escaped, they render as the same visible character.
_INERT = frozenset("`<[]$~")


def _neutralize_colons(text: str) -> str:
    def repl(m: re.Match[str]) -> str:
        slashes = m.group(1)
        escaped = len(slashes) % 2 == 1  # an odd run of backslashes already escapes the colon
        return f"{slashes}{'' if escaped else chr(92)}:{_WJ}"

    return _COLON_TOKEN.sub(repl, text)


def _line_blocks(lines: list[str]) -> list[tuple[bool, list[str]]]:
    """Group lines into (is_fenced_code, lines). Only an unindented fence with a closing fence is code: every other
    line is answer text, whose backticks and tildes are escaped, so it cannot open or close a fence that the
    renderer would see (an indented, container or unclosed fence)."""
    out: list[tuple[bool, list[str]]] = []
    i = 0
    while i < len(lines):
        m = _FENCE_OPEN.match(lines[i])
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            char, size = m.group(1)[0], len(m.group(1))
            close = re.compile(r"^ {0,3}" + re.escape(char) + "{" + str(size) + r",}[ \t]*$")
            end = next((j for j in range(i + 1, len(lines)) if close.match(lines[j])), None)
            if end is not None:
                out.append((True, lines[i : end + 1]))
                i = end + 1
                continue
        out.append((False, [lines[i]]))
        i += 1
    return out


def _escape_text(s: str, *, style_markers: bool) -> str:
    """Make answer text outside code inert: escape `_INERT` characters and neutralize Streamlit colon tokens,
    respecting backslashes already present (an odd run already escapes the next character). Citation markers
    ``[n]`` become code-owned markers."""
    out: list[str] = []
    i, n = 0, len(s)
    while i < n:
        ch = s[i]
        if ch == "\\":
            j = i
            while j < n and s[j] == "\\":
                j += 1
            out.append(s[i:j])
            if (j - i) % 2 == 1 and j < n and (s[j] in _INERT or s[j] == ":"):
                nxt = s[j]
                out.append(nxt + (_WJ if nxt == ":" and j + 1 < n and _TOKEN_CHAR.match(s[j + 1]) else ""))
                i = j + 1
            else:
                i = j
            continue
        if ch == "[" and (i == 0 or not _WORD.match(s[i - 1])) and (m := _MARKER_AT.match(s, i)):
            out.append(f":violet[\\[{m.group(1)}\\]]" if style_markers else f"\\[{m.group(1)}\\]")
            i = m.end()
            continue
        if ch in _INERT:
            out.append("\\" + ch)
        elif ch == ":" and i + 1 < n and _TOKEN_CHAR.match(s[i + 1]):
            out.append("\\:" + _WJ)
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _inline_line(line: str, *, style_markers: bool) -> str:
    """One text line: code spans that close on the same line and contain no pipe are kept verbatim; every other
    backtick is escaped by `_escape_text`, so the renderer cannot pair delimiters across lines, table cells or
    escapes differently from this function (UI-04)."""
    if _TABLE_DELIM.match(line):
        return line  # table alignment row: only pipes, colons, hyphens and blanks
    out: list[str] = []
    pos = i = 0
    while m := _TICKS.search(line, i):
        start, end = m.span()
        k = start
        while k > pos and line[k - 1] == "\\":
            k -= 1
        if (start - k) % 2 == 1:  # the run's first backtick is escaped: the whole run stays text
            i = end
            continue
        size, j, closer = end - start, end, None
        while c := _TICKS.search(line, j):  # CommonMark: the next run of exactly the same length closes
            if c.end() - c.start() == size:
                closer = c
                break
            j = c.end()
        if closer is None:
            i = end
        elif "|" in line[end : closer.start()]:  # a pipe can split a table cell: opener, content, closer are text
            i = closer.end()
        else:
            out.append(_escape_text(line[pos:start], style_markers=style_markers))
            out.append(line[start : closer.end()])
            pos = i = closer.end()
    out.append(_escape_text(line[pos:], style_markers=style_markers))
    return "".join(out)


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
    Streamlit badge, colour, icon or emoji. Citation markers ``[n]`` are then styled by code.

    Code is kept verbatim (Streamlit renders it literally), so the split between code and text must match the
    renderer's exactly (UI-04). Line separators are first normalized to ``\\n`` — Python treats U+2028, NEL, VT,
    FF and CR as line breaks where CommonMark sees one line (or, for a lone CR, the reverse). Then only unindented,
    closed fences and same-line code spans are code; all other text is made inert by `_escape_text`."""
    if not md:
        return ""
    s = "\n".join(md.splitlines())
    s = _TAG.sub("", s)
    s = _IMAGE.sub(lambda m: m.group(1), s)
    s = _LINK.sub(lambda m: m.group(1), s)
    s = _REF_DEF.sub("", s)
    s = _AUTOLINK.sub(lambda m: m.group(1) + ":​", s)  # break auto-link detection
    s = _WWW.sub("www​.", s)
    parts: list[str] = []
    for is_code, lines in _line_blocks(s.split("\n")):
        if is_code:
            parts.extend(lines)
        else:
            parts.extend(_inline_line(line, style_markers=style_markers) for line in lines)
    return "\n".join(parts)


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
