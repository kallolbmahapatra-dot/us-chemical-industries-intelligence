"""Parser of ``{accession}-index-headers.html`` (G §3.6 "SGML header pages"; E-29, E-31; SEC-U-07).

The page is an HTML wrapper around the submission's SGML header, HTML-escaped inside ``<pre>``
(``&lt;SEC-HEADER&gt;``, ``ACCESSION NUMBER:``, one ``FILER:`` section per filer, then one
``&lt;DOCUMENT&gt;`` block per file with ``TYPE``, ``SEQUENCE``, ``FILENAME`` (an HTML link) and
``DESCRIPTION``).

How it is parsed (text only; no HTML or SGML parser, no network, no entity expansion)
    1. the input is bounded (``MAX_HEADER_CHARS``); real HTML tags are removed with a bounded
       pattern (the escaped SGML tags survive this step), then HTML character references are
       decoded once with ``html.unescape``;
    2. the text is read line by line (each line bounded) by a small state machine: top-level
       ``KEY: value`` lines, ``FILER:`` sections with their indented ``KEY: value`` lines in
       order, and ``<DOCUMENT>`` blocks;
    3. values are validated: accession (F §4.1), CIK (10 digits), SIC (the ``[NNNN]`` code),
       dates ``YYYYMMDD``, and every ``FILENAME`` against ``DocumentName`` (a name that fails is a
       hostile or malformed page: the whole header is refused, nothing is partially accepted).

Guarantees: every FILER section, in header order, with its ordinal (1..n); every DOCUMENT block in
page order. Not interpreted: other sections (SUBJECT COMPANY, FILED BY, REPORTING-OWNER …),
addresses and former names.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from datetime import date

from pydantic import ValidationError

from cii.contracts.sec_payloads import FilingDocument, FilingDocumentList, HeaderFiler
from cii.sec.urls import is_document_name

MAX_HEADER_CHARS = 8 * 1024 * 1024
MAX_LINE_CHARS = 4096
MAX_FILERS = 500
MAX_DOCUMENTS = 10_000
MAX_ITEMS = 100

_TAG = re.compile(r"<[^<>]{0,2048}>")
_KEY_VALUE = re.compile(r"([A-Z][A-Z0-9 \-/]{0,62}[A-Z0-9]):[ \t]*(.*)")
_SECTION = re.compile(r"([A-Z][A-Z0-9 \-]{0,40}[A-Z]):[ \t]*")
_SGML = re.compile(r"<(/?[A-Z][A-Z0-9\-]{0,40})>[ \t]*(.*)")
_ACCESSION = re.compile(r"[0-9]{10}-[0-9]{2}-[0-9]{6}")
_CIK = re.compile(r"[0-9]{10}")
_SIC_CODE = re.compile(r"\[([0-9]{4})\][ \t]*")
_MMDD = re.compile(r"[0-9]{4}")
_YYYYMMDD = re.compile(r"([0-9]{4})([0-9]{2})([0-9]{2})")
_SEQUENCE = re.compile(r"[0-9]{1,6}")

_FILER_KEYS = {
    "COMPANY CONFORMED NAME": "conformed_name",
    "CENTRAL INDEX KEY": "cik",
    "STANDARD INDUSTRIAL CLASSIFICATION": "sic",
    "STATE OF INCORPORATION": "state_of_incorporation",
    "FISCAL YEAR END": "fiscal_year_end_mmdd",
    "FORM TYPE": "form_type",
    "SEC FILE NUMBER": "file_number",
    "FILM NUMBER": "film_number",
}


class HeaderParseError(ValueError):
    """The page is not a well-formed index-headers page. ``reason`` is a short slug."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass
class _Document:
    values: dict[str, str] = field(default_factory=dict)


def _clean(value: str) -> str | None:
    text = " ".join(value.split())
    return text or None


def _date(value: str | None, reason: str) -> date | None:
    if value is None:
        return None
    match = _YYYYMMDD.fullmatch(value)
    if match is None:
        raise HeaderParseError(reason)
    try:
        return date(int(match[1]), int(match[2]), int(match[3]))
    except ValueError:
        raise HeaderParseError(reason) from None


def _sic(value: str | None) -> str | None:
    if value is None:
        return None
    match = _SIC_CODE.search(value)
    if match is not None:
        return match[1]
    return value if _MMDD.fullmatch(value) else None


def _filer(ordinal: int, values: dict[str, str]) -> HeaderFiler:
    cik = values.get("cik")
    name = values.get("conformed_name")
    if cik is None or _CIK.fullmatch(cik) is None or int(cik) == 0:
        raise HeaderParseError("filer_cik_invalid")
    if name is None:
        raise HeaderParseError("filer_name_missing")
    fiscal = values.get("fiscal_year_end_mmdd")
    try:
        return HeaderFiler(
            ordinal=ordinal,
            cik=cik,
            conformed_name=name,
            sic=_sic(values.get("sic")),
            state_of_incorporation=values.get("state_of_incorporation"),
            fiscal_year_end_mmdd=fiscal if fiscal and _MMDD.fullmatch(fiscal) else None,
            form_type=values.get("form_type"),
            file_number=values.get("file_number"),
            film_number=values.get("film_number"),
        )
    except ValidationError:
        raise HeaderParseError("filer_invalid") from None


def _document(block: _Document) -> FilingDocument:
    values = block.values
    doc_type = values.get("TYPE")
    sequence = values.get("SEQUENCE")
    file_name = values.get("FILENAME")
    if doc_type is None or sequence is None or file_name is None:
        raise HeaderParseError("document_incomplete")
    if _SEQUENCE.fullmatch(sequence) is None:
        raise HeaderParseError("document_sequence_invalid")
    if not is_document_name(file_name):
        raise HeaderParseError("document_name_invalid")
    try:
        return FilingDocument(
            sequence=int(sequence),
            sec_document_type=doc_type,
            file_name=file_name,
            description=values.get("DESCRIPTION"),
        )
    except ValidationError:
        raise HeaderParseError("document_invalid") from None


def _lines(page: str) -> list[str]:
    if len(page) > MAX_HEADER_CHARS:
        raise HeaderParseError("too_large")
    text = html.unescape(_TAG.sub("", page))
    lines = text.splitlines()
    if any(len(line) > MAX_LINE_CHARS for line in lines):
        raise HeaderParseError("line_too_long")
    return lines


def parse_index_headers(page: str) -> FilingDocumentList:
    """Parse the text of an index-headers page; raises ``HeaderParseError`` when malformed."""
    top: dict[str, str] = {}
    items: list[str] = []
    filers: list[HeaderFiler] = []
    documents: list[FilingDocument] = []
    in_header = False
    header_seen = False
    current_filer: dict[str, str] | None = None
    current_document: _Document | None = None
    in_text = False

    def close_filer() -> None:
        nonlocal current_filer
        if current_filer is not None:
            if len(filers) >= MAX_FILERS:
                raise HeaderParseError("too_many_filers")
            filers.append(_filer(len(filers) + 1, current_filer))
            current_filer = None

    for raw in _lines(page):
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            continue
        sgml = _SGML.fullmatch(stripped)
        if in_text:
            # A document's TEXT section is never interpreted. On real EDGAR index-headers pages it
            # holds only a link to the file and is NOT closed: the block goes straight from <TEXT>
            # to </DOCUMENT>. So </DOCUMENT> ends the text section too (and is then handled
            # below); waiting for a </TEXT> that never comes swallowed every later document and
            # refused every real page as "document_unterminated".
            if sgml is not None and sgml[1] == "/DOCUMENT":
                in_text = False
            else:
                in_text = sgml is None or sgml[1] != "/TEXT"
                continue
        if sgml is not None:
            tag, value = sgml[1], sgml[2]
            if tag == "TEXT":
                in_text = True
            elif tag == "SEC-HEADER":
                in_header, header_seen = True, True
            elif tag == "/SEC-HEADER":
                close_filer()
                in_header = False
            elif tag == "DOCUMENT":
                if current_document is not None:
                    raise HeaderParseError("document_unterminated")
                current_document = _Document()
            elif tag == "/DOCUMENT":
                if current_document is None:
                    raise HeaderParseError("document_unopened")
                if len(documents) >= MAX_DOCUMENTS:
                    raise HeaderParseError("too_many_documents")
                documents.append(_document(current_document))
                current_document = None
            elif current_document is not None and tag in ("TYPE", "SEQUENCE", "FILENAME",
                                                          "DESCRIPTION"):
                cleaned = _clean(value)
                if cleaned is not None:
                    current_document.values.setdefault(tag, cleaned)
            continue
        if not in_header:
            continue
        indented = line[:1] in (" ", "\t")
        section = None if indented else _SECTION.fullmatch(line)
        if section is not None:
            close_filer()
            if section[1] == "FILER":
                current_filer = {}
            continue
        pair = _KEY_VALUE.fullmatch(stripped)
        if pair is None:
            continue
        key, value = pair[1], _clean(pair[2])
        if indented:
            if current_filer is not None and key in _FILER_KEYS and value is not None:
                current_filer.setdefault(_FILER_KEYS[key], value)
            continue
        close_filer()
        if value is None:
            continue
        if key == "ITEM INFORMATION":
            if len(items) >= MAX_ITEMS:
                raise HeaderParseError("too_many_items")
            items.append(value)
        else:
            top.setdefault(key, value)

    if current_document is not None:
        raise HeaderParseError("document_unterminated")
    close_filer()
    if not header_seen:
        raise HeaderParseError("sec_header_missing")
    accession = top.get("ACCESSION NUMBER")
    if accession is None or _ACCESSION.fullmatch(accession) is None:
        raise HeaderParseError("accession_invalid")
    submission_type = top.get("CONFORMED SUBMISSION TYPE")
    if submission_type is None:
        raise HeaderParseError("submission_type_missing")
    filed = _date(top.get("FILED AS OF DATE"), "filed_as_of_date_invalid")
    if filed is None:
        raise HeaderParseError("filed_as_of_date_missing")
    if not filers:
        raise HeaderParseError("filers_missing")
    try:
        return FilingDocumentList(
            accession_number=accession,
            submission_type=submission_type,
            period_of_report=_date(top.get("CONFORMED PERIOD OF REPORT"), "period_invalid"),
            filed_as_of_date=filed,
            date_as_of_change=_date(top.get("DATE AS OF CHANGE"), "date_as_of_change_invalid"),
            filers=filers,
            item_information=items,
            documents=documents,
        )
    except ValidationError:
        raise HeaderParseError("header_invalid") from None


def decode_header_bytes(data: bytes) -> str:
    """UTF-8, falling back to Latin-1 (SGML headers are ASCII in practice)."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


__all__ = ["HeaderParseError", "decode_header_bytes", "parse_index_headers"]
