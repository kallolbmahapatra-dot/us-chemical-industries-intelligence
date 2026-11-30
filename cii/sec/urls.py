"""``EdgarUrls``: the only builder of SEC URLs (F §2.2 ``SecUrls``; G §2; K §3 T-09, K §8).

Guarantees
    * Every URL is assembled from components that were validated first, each with ``fullmatch``
      against the normative pattern (conventions §2.1, ``specs/sec_access_policy`` ``validation``):
      ``cik10`` (10 digits, not all zeros), accession ``NNNNNNNNNN-YY-NNNNNN``, ``DocumentName``,
      submissions page names ``CIK##########-submissions-NNN.json``, taxonomy and tag slugs.
      Anything else (another type, a trailing newline, ``..``, ``/``, ``%``, a scheme, a host,
      full-width digits) is refused with ``SecError(SEC_SCHEMA_MISMATCH)`` before a URL exists.
    * Archive URLs use ``cik_int`` of the CIK they are given. The caller passes the filing's
      verified ``archive_cik`` (G §2.1) or, for the archive probe only, a candidate CIK; the
      builder never derives a CIK from an accession prefix.
    * Hosts are ``www.sec.gov`` and ``data.sec.gov`` only; ``require_sec_url`` re-checks any
      URL before the client sends it (scheme, host allowlist, no user information, port, query,
      fragment, dot segments, backslashes or percent-encoding).

Not done here: no I/O, no clock, no normalisation of sloppy input (``cik10`` normalisation is the
caller's job through ``cii.contracts.ids.cik10``).
"""

from __future__ import annotations

import re
from typing import Final
from urllib.parse import urlsplit

from cii.contracts.enums import ErrorCode
from cii.contracts.errors import SecError
from cii.contracts.ids import accession_nodash, cik_int
from cii.sec.errors import sec_error

WWW_HOST: Final = "www.sec.gov"
DATA_HOST: Final = "data.sec.gov"
ALLOWED_HOSTS: Final = frozenset({WWW_HOST, DATA_HOST})

_ARCHIVES = f"https://{WWW_HOST}/Archives/edgar/data"
_DATA = f"https://{DATA_HOST}"

_CIK10 = re.compile(r"[0-9]{10}")
_ACCESSION = re.compile(r"[0-9]{10}-[0-9]{2}-[0-9]{6}")
# DocumentName (F §4.1): an optional "xsl<alnum>/" rendering prefix, then a name that starts with
# a letter or digit and holds letters, digits, '.', '_' and '-' only (no '/', no '%').
_DOCUMENT_NAME = re.compile(r"(xsl[A-Za-z0-9]+/)?[A-Za-z0-9][A-Za-z0-9._\-]{0,199}")
_SUBMISSIONS_PAGE = re.compile(r"CIK[0-9]{10}-submissions-[0-9]{3}\.json")
# XBRL taxonomy prefixes used by the Company Concept API (us-gaap, dei, ifrs-full, srt, invest).
_TAXONOMY = re.compile(r"[a-z][a-z0-9\-]{0,31}")
# Concept local names of the standard taxonomies: letters and digits (underscore tolerated).
_TAG = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,199}")


def _invalid(component: str) -> SecError:
    return sec_error(
        ErrorCode.SEC_SCHEMA_MISMATCH,
        retryable=False,
        failure=f"invalid_{component}",
        component="sec_urls",
    )


def _require(value: object, pattern: re.Pattern[str], component: str) -> str:
    if type(value) is not str or pattern.fullmatch(value) is None:
        raise _invalid(component)
    return value


def require_cik10(value: object) -> str:
    cik = _require(value, _CIK10, "cik")
    if int(cik) == 0:
        raise _invalid("cik")
    return cik


def require_accession(value: object) -> str:
    return _require(value, _ACCESSION, "accession")


def require_document_name(value: object) -> str:
    return _require(value, _DOCUMENT_NAME, "document_name")


def require_submissions_page_name(value: object) -> str:
    return _require(value, _SUBMISSIONS_PAGE, "submissions_page")


def is_document_name(value: object) -> bool:
    return type(value) is str and _DOCUMENT_NAME.fullmatch(value) is not None


def require_sec_url(url: object) -> str:
    """Re-check a URL before it is requested: https, allowlisted host, plain path only."""
    if type(url) is not str or not url.isascii() or any(ch in url for ch in "\\%\r\n\t "):
        raise _invalid("url")
    parts = urlsplit(url)
    path_segments = parts.path.split("/")[1:]
    if (
        parts.scheme != "https"
        or parts.hostname not in ALLOWED_HOSTS
        or parts.netloc != parts.hostname
        or parts.query
        or parts.fragment
        or not parts.path.startswith("/")
        or any(segment in (".", "..") for segment in path_segments)
        or "//" in parts.path
    ):
        raise _invalid("url")
    return url


def url_path(url: str) -> str:
    """The path of an SEC URL (for logs and error details; SEC URLs carry no query)."""
    return urlsplit(url).path


def url_host(url: str) -> str:
    return urlsplit(url).hostname or ""


class EdgarUrls:
    """``SecUrls`` (F §2.2): pure functions of validated components (endpoints of the policy)."""

    def submissions(self, cik: str) -> str:
        return f"{_DATA}/submissions/CIK{require_cik10(cik)}.json"

    def submissions_page(self, file_name: str) -> str:
        return f"{_DATA}/submissions/{require_submissions_page_name(file_name)}"

    def companyfacts(self, cik: str) -> str:
        return f"{_DATA}/api/xbrl/companyfacts/CIK{require_cik10(cik)}.json"

    def companyconcept(self, cik: str, taxonomy: str, tag: str) -> str:
        cik10 = require_cik10(cik)
        prefix = _require(taxonomy, _TAXONOMY, "taxonomy")
        name = _require(tag, _TAG, "tag")
        return f"{_DATA}/api/xbrl/companyconcept/CIK{cik10}/{prefix}/{name}.json"

    def filing_directory(self, cik: str, accession: str) -> str:
        directory = cik_int(require_cik10(cik))
        return f"{_ARCHIVES}/{directory}/{accession_nodash(require_accession(accession))}/"

    def filing_index_headers(self, cik: str, accession: str) -> str:
        return f"{self.filing_directory(cik, accession)}{accession}-index-headers.html"

    def filing_index_json(self, cik: str, accession: str) -> str:
        return f"{self.filing_directory(cik, accession)}index.json"

    def filing_index_page(self, cik: str, accession: str) -> str:
        return f"{self.filing_directory(cik, accession)}{accession}-index.html"

    def document(self, cik: str, accession: str, document_name: str) -> str:
        directory = self.filing_directory(cik, accession)
        return f"{directory}{require_document_name(document_name)}"

    def bulk_submissions(self) -> str:
        """The census ZIP (G §2 table, ``endpoints.bulk_submissions``)."""
        return f"https://{WWW_HOST}/Archives/edgar/daily-index/bulkdata/submissions.zip"


__all__ = [
    "ALLOWED_HOSTS",
    "DATA_HOST",
    "WWW_HOST",
    "EdgarUrls",
    "is_document_name",
    "require_accession",
    "require_cik10",
    "require_document_name",
    "require_sec_url",
    "require_submissions_page_name",
    "url_host",
    "url_path",
]
