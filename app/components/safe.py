"""Safe rendering helpers (J §1.5, K T-08).

* Data-derived text is Markdown-escaped before it is placed in templates.
* Service-provided answer Markdown is sanitized: raw HTML, images, links, link reference definitions,
  auto-links and LaTeX delimiters are neutralized. Links are only ever built by code from validated SEC URLs.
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


def md_escape(text: object) -> str:
    """Escape Markdown control characters (and `$`, which Streamlit renders as LaTeX)."""
    return _MD_SPECIAL.sub(r"\\\1", str(text))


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
    """Neutralize anything in service/model Markdown that could render as HTML, a link, an image or math."""
    if not md:
        return ""
    s = _TAG.sub("", md)
    s = _IMAGE.sub(lambda m: m.group(1), s)
    s = _LINK.sub(lambda m: m.group(1), s)
    s = _REF_DEF.sub("", s)
    s = _AUTOLINK.sub(lambda m: m.group(1) + ":​", s)  # break auto-link detection
    s = _WWW.sub("www​.", s)
    s = _DOLLAR.sub(r"\\$", s)
    if style_markers:
        s = _MARKER.sub(lambda m: f":violet[\\[{m.group(1)}\\]]", s)
    return s


def to_plain_text(md: str | None) -> str:
    """A copyable plain-text version of an answer (Markdown escapes removed)."""
    if not md:
        return ""
    s = _TAG.sub("", md)
    s = re.sub(r"\\([\\`*_{}\[\]()#+\-.!|<>~$])", r"\1", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    s = re.sub(r"^#{1,6}\s*", "", s, flags=re.MULTILINE)
    return s.strip()


def validated_sec_url(url: str | None, *, accession: str | None, cik: str | None = None) -> str | None:
    """Return `url` only if it is a structurally valid SEC Archive URL for this accession (and CIK)."""
    return url if is_valid_archive_url(url, accession=accession, cik=cik) else None
