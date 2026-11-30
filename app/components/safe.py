"""Safe rendering helpers.

Everything the backend or a model sends is *data*, never markup:

* ``st.markdown`` is called with HTML disabled and only on text that went through :func:`plain` /
  :func:`md_escape`; ``st.html`` only ever receives code-owned static strings (the stylesheet, fixed layout).
* Markdown control characters are escaped, and so are Streamlit's own extensions (``:green-badge[...]``,
  ``:red[...]``, ``:material/...:`` icons, ``:emoji:`` shortcodes). Verified in Chromium against Streamlit 1.66.1
  during UI-04: a backslash before the colon stops directive parsing, but icons and emoji match on the unescaped
  text, so an invisible WORD JOINER is also inserted after the colon. Service text therefore can never draw a
  badge that looks like a code-owned trust badge ("Verified", "A · Ready", "Demo data").
* Links are only built from validated SEC URLs (``app.components.sec_links``).
"""

from __future__ import annotations

import re

_MD_SPECIAL = re.compile(r"([\\`*_{}\[\]#+!|<>~$])")
_COLON_TOKEN = re.compile(r"(\\*):(?=[A-Za-z0-9_+\-:])")
_WJ = "⁠"  # WORD JOINER: invisible, stops :icon: / :emoji: shortcode matching


def _neutralize_colons(text: str) -> str:
    def repl(m: re.Match[str]) -> str:
        slashes = m.group(1)
        escaped = len(slashes) % 2 == 1  # an odd run of backslashes already escapes the colon
        return f"{slashes}{'' if escaped else chr(92)}:{_WJ}"

    return _COLON_TOKEN.sub(repl, text)


def md_escape(text: object) -> str:
    """Escape Markdown control characters, ``$`` (LaTeX) and Streamlit directives, icons and emoji shortcodes."""
    return _neutralize_colons(_MD_SPECIAL.sub(r"\\\1", str(text)))


def plain(text: object, limit: int | None = None) -> str:
    """Escape and optionally truncate a single-line value (whitespace collapsed)."""
    s = " ".join(str(text).split())
    if limit and len(s) > limit:
        s = s[: limit - 1].rstrip() + "…"
    return md_escape(s)


def paragraph(text: object, limit: int | None = None) -> str:
    """Escape multi-line text, keeping paragraph breaks."""
    s = str(text).replace("\r\n", "\n").replace("\r", "\n").strip()
    if limit and len(s) > limit:
        s = s[: limit - 1].rstrip() + "…"
    return "\n\n".join(md_escape(" ".join(p.split())) for p in re.split(r"\n\s*\n", s) if p.strip())


def code(text: object) -> str:
    """An inline code span for data (CIKs, accessions, formulas). Escapes are literal inside code spans, so the
    text is not Markdown-escaped; backticks, pipes (table cells) and newlines are neutralized instead."""
    s = " ".join(str(text).split()).replace("`", "ʼ").replace("|", "∣")
    return f"`{s or '—'}`"


def tooltip(text: object) -> str:
    """``help=`` tooltips are rendered as Markdown too."""
    return plain(text, 240)
