"""Structural validation of SEC Archive URLs before the UI renders an outbound link.

Links are only ever built by code from URLs that pass this check: https, host ``www.sec.gov``, path
``/Archives/edgar/data/<cik>/<accession-without-dashes>/<document>``, no query string, credentials or port.
A backend that sends anything else (or nothing) gets no link, never a guess. The check is structural: confirming
the archive CIK against the filing header (co-registrants) is the backend's job and arrives as a validated URL.
Ported from the Chromium-verified UI-01 implementation.

Demo data never links out. When the backend reports ``service_mode = demo_fixture`` (synthetic issuers whose
CIKs may collide with real SEC registrants), ``app/main.py`` turns outbound links off for the run with
``set_outbound_links_enabled(False)``: every check below then answers False, so no page renders a link to
sec.gov for a fictional company, whatever URLs the demo responses carry.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

_outbound_links_enabled = True


def set_outbound_links_enabled(enabled: bool) -> None:
    """Allow (live data) or suppress (demo data, unknown backend) every outbound SEC link."""
    global _outbound_links_enabled
    _outbound_links_enabled = enabled


def outbound_links_enabled() -> bool:
    return _outbound_links_enabled


_DOC = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]{0,199}$")
_INDEX_DOC = re.compile(r"^[0-9]{10}-[0-9]{2}-[0-9]{6}-index\.html?$")


def is_valid_archive_url(url: str | None, *, accession: str | None, cik: str | None = None) -> bool:
    """True iff ``url`` is an https://www.sec.gov Archive URL for ``accession`` (and ``cik``, when given)."""
    if not _outbound_links_enabled or not url or not accession:
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    if parts.scheme != "https" or parts.netloc != "www.sec.gov" or parts.query or parts.username or parts.port:
        return False
    if parts.fragment and not re.fullmatch(r"[A-Za-z0-9_\-.:]{1,100}", parts.fragment):
        return False
    segs = parts.path.split("/")
    # ['', 'Archives', 'edgar', 'data', '{cik_int}', '{accession_nodash}', '{document}']
    if len(segs) != 7 or segs[1:4] != ["Archives", "edgar", "data"]:
        return False
    cik_int, acc_nodash, doc = segs[4], segs[5], segs[6]
    if not re.fullmatch(r"[1-9][0-9]{0,9}", cik_int):
        return False
    if cik is not None and int(cik) != int(cik_int):
        return False
    if acc_nodash != accession.replace("-", "") or not re.fullmatch(r"[0-9]{18}", acc_nodash):
        return False
    return bool(_DOC.match(doc) or _INDEX_DOC.match(doc)) and ".." not in doc


def validated_sec_url(url: str | None, *, accession: str | None, cik: str | None = None) -> str | None:
    """Return ``url`` only if it is a structurally valid SEC Archive URL for this accession (and CIK)."""
    return url if is_valid_archive_url(url, accession=accession, cik=cik) else None


def is_sec_url(url: str | None) -> bool:
    """A plain https link to SEC's public hosts (company pages, submissions, Company Facts). No query, no port."""
    if not _outbound_links_enabled or not url:
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return (
        parts.scheme == "https"
        and parts.netloc in ("www.sec.gov", "data.sec.gov")
        and not parts.username
        and not parts.port
        and ".." not in parts.path
    )
