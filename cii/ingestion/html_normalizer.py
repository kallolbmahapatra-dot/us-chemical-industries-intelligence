"""HTML -> normalized block stream (H §1.1; G §3.6 safe handling of SEC HTML).

Guarantees:

* Decoding follows H §1.1 and records the decision: a byte-order mark, else the HTTP header
  charset, else ``<meta charset>``/``http-equiv``, else UTF-8, then Windows-1252 (strict decoding
  throughout; the WHATWG rule that ``iso-8859-1``/``us-ascii`` labels mean Windows-1252 is
  applied). Nothing decodable -> ``PARSE_DECODE_FAILED``.
* Parsing uses the lxml HTML parser with ``no_network=True`` and ``huge_tree=False`` (depth and
  size limits stay on); the HTML parser never loads a DTD or expands declared entities. Input is
  bounded by ``max_input_bytes``.
* Cleaning drops ``script``, ``style``, ``head``, comments, processing instructions, elements
  with ``display:none`` and the inline-XBRL hidden header (``ix:header``); other ``ix:*``
  elements are unwrapped (their text is kept, their fact ids are not anchors).
* Blocks: ``heading`` (h1-h6, or short standalone lines that are entirely bold or upper-case),
  ``paragraph``, ``list_item``, ``table`` and zero-length ``page_break`` markers, in document
  order. Data tables keep a cell matrix with detected header rows and render as pipe rows;
  layout tables (every row with at most one non-empty cell) are flattened to paragraphs.
  DEVIATION (reported): a table with a single non-empty row is also flattened, because EDGAR
  lays out item headings as one-row, two-cell tables ("Item 1A." | "Risk Factors").
* Text normalization is exactly NFKC, no-break spaces to spaces, whitespace runs collapsed;
  blocks are joined by ``\\n\\n`` and table rows by ``\\n``. No case folding, no other change.
* Offsets: every block has ``char_start``/``char_end`` in the concatenated text.
* Page hints come from CSS page breaks; a short page-number block just before a break labels
  the blocks of that page ``"page N (approximate)"``.

Not done here: sectioning (``cii.ingestion.sectioners``), anything that needs the network.
"""

from __future__ import annotations

import codecs
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Literal

from lxml import etree

from cii.contracts.enums import ErrorCode
from cii.contracts.ids import sha256_hex
from cii.ingestion.errors import parse_error
from cii.ingestion.models import (
    PARAGRAPH_SEPARATOR,
    TABLE_ROW_SEPARATOR,
    BlockLink,
    BlockType,
    DecodeDecision,
    NormalizedBlock,
    NormalizedDocument,
    TableData,
)

NORMALIZER_NAME = "cii.ingestion.html_normalizer"
NORMALIZER_VERSION = "1.0.0"
DEFAULT_MAX_INPUT_BYTES = 52_428_800  # sec_access_policy.v1.1 size_limits_bytes.document

HEADING_MAX_CHARS = 200
HEADING_MAX_WORDS = 25
_SNIFF_BYTES = 4096
_HTML_SNIFF_BYTES = 65536

_DROP_TAGS = frozenset({"script", "style", "head", "ix:header"})
_BLOCK_TAGS = frozenset(
    {
        "address", "article", "aside", "blockquote", "body", "caption", "center", "dd", "div",
        "dl", "dt", "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4",
        "h5", "h6", "header", "html", "li", "main", "nav", "ol", "p", "pre", "section", "td",
        "th", "tr", "ul",
    }
)  # fmt: skip
_HEADING_TAGS = {f"h{level}": level for level in range(1, 7)}
_BOLD_TAGS = frozenset({"b", "strong"})

_DISPLAY_NONE = re.compile(r"display\s*:\s*none", re.IGNORECASE)
_BOLD_STYLE = re.compile(r"font-weight\s*:\s*(bold|bolder|[6-9]00)\b", re.IGNORECASE)
_BREAK_BEFORE = re.compile(
    r"(page-break-before\s*:\s*always|break-before\s*:\s*page)", re.IGNORECASE
)
_BREAK_AFTER = re.compile(r"(page-break-after\s*:\s*always|break-after\s*:\s*page)", re.IGNORECASE)
_WHITESPACE = re.compile(r"\s+")
_META_CHARSET = re.compile(
    rb"<meta[^>]{0,512}?charset\s*=\s*[\"']?\s*([A-Za-z0-9._:\-]{1,40})",
    re.IGNORECASE,
)
_HTTP_CHARSET = re.compile(r"charset\s*=\s*[\"']?\s*([A-Za-z0-9._:\-]{1,40})", re.IGNORECASE)
_HTML_MARKER = re.compile(r"<\s*(html|body|p|div|table|font|span|br)\b", re.IGNORECASE)
_PAGE_NUMBER = re.compile(
    r"^(?:page\s+)?[-–—]?\s*([0-9]{1,4}|[ivxlcdm]{1,8}|[A-Z]{1,2}-[0-9]{1,3})\s*[-–—]?$",
    re.IGNORECASE,
)
_AMOUNT = re.compile(
    r"^[(\-–—]?\s*(?:US)?[$€£]?\s*[(\-–—]?\s*[0-9][0-9,]*(?:\.[0-9]+)?\s*\)?\s*%?\)?$"
)
_DASH_ONLY = re.compile(r"^[-–—]+$")
_YEAR = re.compile(r"^(?:19|20)[0-9]{2}$")
_PREFIX_CELLS = frozenset({"$", "€", "£", "US$"})
_SUFFIX_CELLS = frozenset({")", "%", ")%", "%)"})

# Codec names (``codecs.lookup(...).name``) the decoder accepts from a declaration.
_ALLOWED_CODECS = frozenset(
    {"utf-8", "utf-16", "utf-16-le", "utf-16-be", "cp1252", "iso8859-15", "latin-1", "ascii"}
)
# WHATWG: these labels are decoded as windows-1252.
_AS_CP1252 = frozenset({"latin-1", "ascii"})
_UNSUPPORTED_MAGIC = (b"%PDF-", b"GIF87a", b"GIF89a", b"\x89PNG", b"\xff\xd8\xff", b"PK\x03\x04")


def normalize_text(value: str) -> str:
    """H §1.1 text normalization of one block or cell: NFKC, no-break space, whitespace runs."""
    text = unicodedata.normalize("NFKC", value).replace(" ", " ")
    return _WHITESPACE.sub(" ", text).strip()


def amount_like(cell: str) -> bool:
    """A numeric amount cell (a four-digit year alone is not an amount: it is a column label)."""
    if _YEAR.match(cell):
        return False
    return bool(_AMOUNT.match(cell) or _DASH_ONLY.match(cell))


def detect_header_rows(
    rows: list[tuple[str, ...]], marked: list[bool] | None = None, bold: list[bool] | None = None
) -> int:
    """Leading header rows of a rendered data table.

    A leading row is a header when it is marked (``th``/``thead``) or has no amount-like cell; at
    most three header rows and at least one data row remain. A table without any amount keeps a
    single header row only when its first row is marked or bold.
    """
    if len(rows) < 2:
        return 0
    marked = marked or [False] * len(rows)
    bold = bold or [False] * len(rows)
    if not any(amount_like(cell) for row in rows for cell in row):
        return 1 if marked[0] or bold[0] else 0
    count = 0
    for index, row in enumerate(rows):
        if count >= 3 or index >= len(rows) - 1:
            break
        if marked[index] or not any(amount_like(cell) for cell in row):
            count += 1
            continue
        break
    return count


def render_table_rows(cells: Iterable[Iterable[str]]) -> str:
    return TABLE_ROW_SEPARATOR.join("| " + " | ".join(row) + " |" for row in cells)


@dataclass
class _Segment:
    text: str
    bold: bool


@dataclass
class _RawBlock:
    block_type: BlockType
    text: str
    level: int | None = None
    anchors: tuple[str, ...] = ()
    html_anchor: str | None = None
    table: TableData | None = None
    links: tuple[BlockLink, ...] = ()
    bold: bool = False


@dataclass
class _Cell:
    text: str
    bold: bool
    marked: bool
    anchors: list[str] = field(default_factory=list)
    links: list[tuple[str, str]] = field(default_factory=list)


def _style(element: Any) -> str:
    value = element.get("style")
    return value if isinstance(value, str) else ""


def _tag(element: Any) -> str | None:
    return element.tag.lower() if isinstance(element.tag, str) else None


def _dropped(element: Any, tag: str) -> bool:
    return tag in _DROP_TAGS or bool(_DISPLAY_NONE.search(_style(element)))


def _bold(element: Any, tag: str) -> bool:
    return tag in _BOLD_TAGS or bool(_BOLD_STYLE.search(_style(element)))


def _fragment_target(element: Any, tag: str) -> str | None:
    if tag != "a":
        return None
    href = element.get("href")
    if isinstance(href, str) and href.startswith("#") and len(href) > 1:
        return href[1:].strip()[:200] or None
    return None


def _anchor_ids(element: Any, tag: str) -> list[str]:
    if tag.startswith("ix:"):
        return []  # inline-XBRL fact ids are not navigation anchors
    ids: list[str] = []
    for attribute in ("id", "name") if tag == "a" else ("id",):
        value = element.get(attribute)
        if isinstance(value, str) and value.strip():
            ids.append(value.strip()[:200])
    return ids


def _heading_like(text: str, all_bold: bool) -> bool:
    if len(text) > HEADING_MAX_CHARS or len(text.split()) > HEADING_MAX_WORDS:
        return False
    letters = [char for char in text if char.isalpha()]
    if not letters or _PAGE_NUMBER.match(text):
        return False
    upper = len(letters) >= 3 and all(char.isupper() for char in letters)
    return all_bold or upper


class _Walker:
    """Iterative DOM walk (no recursion, so deep trees cannot exhaust the Python stack)."""

    def __init__(self) -> None:
        self.blocks: list[_RawBlock] = []
        self._segments: list[_Segment] = []
        self._has_text = False
        self._pending_anchors: list[str] = []
        self._block_anchors: tuple[str, ...] = ()
        self._current_anchor: str | None = None
        self._block_anchor_at_start: str | None = None
        self._links: list[tuple[str, str]] = []
        self._open_links: list[tuple[str, int]] = []
        self._contexts: list[str] = []
        self._bold_depth = 0

    # --- inline text --------------------------------------------------------------------

    def text(self, value: str | None) -> None:
        if not value:
            return
        if not self._has_text and value.strip():
            self._has_text = True
            self._attach_pending()
        self._segments.append(_Segment(value, self._bold_depth > 0))

    def _attach_pending(self) -> None:
        self._block_anchors = tuple(self._pending_anchors)
        if self._pending_anchors:
            self._current_anchor = self._pending_anchors[-1]
        self._pending_anchors = []
        self._block_anchor_at_start = self._current_anchor

    def anchors(self, ids: list[str]) -> None:
        self._pending_anchors.extend(ids)

    def flush(self) -> None:
        raw = "".join(segment.text for segment in self._segments)
        text = normalize_text(raw)
        all_bold = bool(text) and all(
            segment.bold for segment in self._segments if segment.text.strip()
        )
        links = tuple(
            BlockLink(target=target, text=normalize_text(link_text), context=text)
            for target, link_text in self._links
        )
        self._segments = []
        self._links = []
        self._open_links = []
        anchors = self._block_anchors
        html_anchor = self._block_anchor_at_start
        has_text = self._has_text
        self._has_text = False
        self._block_anchors = ()
        if not text or not has_text:
            return
        context = self._contexts[-1] if self._contexts else "p"
        level = _HEADING_TAGS.get(context)
        if level is not None:
            block_type = BlockType.heading
        elif context == "li":
            block_type = BlockType.list_item
        else:
            block_type = BlockType.heading if _heading_like(text, all_bold) else BlockType.paragraph
        self.blocks.append(
            _RawBlock(
                block_type=block_type,
                text=text,
                level=level,
                anchors=anchors,
                html_anchor=html_anchor,
                links=links,
                bold=all_bold,
            )
        )

    def page_break(self) -> None:
        self.flush()
        if self.blocks and self.blocks[-1].block_type is BlockType.page_break:
            return
        if not self.blocks:
            return  # a break before any content carries no page information
        self.blocks.append(_RawBlock(block_type=BlockType.page_break, text=""))

    # --- traversal ------------------------------------------------------------------------

    def walk(self, root: Any) -> None:
        # Stack entries: (element, exiting, flags) with flags = (block, bold, link, break_after).
        stack: list[tuple[Any, bool, tuple[bool, bool, bool, bool]]] = [
            (root, False, (False, False, False, False))
        ]
        while stack:
            element, exiting, flags = stack.pop()
            if exiting:
                self._exit(element, flags)
                continue
            tag = _tag(element)
            if tag is None:
                self.text(element.tail)
                continue
            if _dropped(element, tag):
                self.text(element.tail)
                continue
            self.anchors(_anchor_ids(element, tag))
            style = _style(element)
            if _BREAK_BEFORE.search(style):
                self.page_break()
            break_after = bool(_BREAK_AFTER.search(style))
            if tag == "table":
                self.flush()
                self._table(element)
                if break_after:
                    self.page_break()
                self.text(element.tail)
                continue
            if tag == "hr":
                self.flush()
                if break_after:
                    self.page_break()
                self.text(element.tail)
                continue
            if tag == "br":
                self.text(" ")
                self.text(element.tail)
                continue
            block = tag in _BLOCK_TAGS
            if block:
                self.flush()
                self._contexts.append(tag)
            bold = _bold(element, tag)
            if bold:
                self._bold_depth += 1
            target = _fragment_target(element, tag)
            if target is not None:
                self._open_links.append((target, len(self._segments)))
            stack.append((element, True, (block, bold, target is not None, break_after)))
            self.text(element.text)
            for child in reversed(element):
                stack.append((child, False, (False, False, False, False)))

    def _exit(self, element: Any, flags: tuple[bool, bool, bool, bool]) -> None:
        block, bold, link, break_after = flags
        if link and self._open_links:
            target, first = self._open_links.pop()
            self._links.append(
                (target, "".join(segment.text for segment in self._segments[first:]))
            )
        if bold:
            self._bold_depth -= 1
        if block:
            self.flush()
            self._contexts.pop()
        if break_after:
            self.page_break()
        self.text(element.tail)

    # --- tables -------------------------------------------------------------------------------

    def _table(self, table: Any) -> None:
        rows: list[list[_Cell]] = []
        for row in _table_rows(table):
            cells = [_cell(cell) for cell in row]
            if any(cell.text for cell in cells):
                rows.append(cells)
        if not rows:
            return
        non_empty = [[cell for cell in row if cell.text] for row in rows]
        if len(non_empty) == 1 or all(len(row) <= 1 for row in non_empty):
            for row in non_empty:
                self._layout_row(row)
            return
        rendered: list[tuple[str, ...]] = []
        marked: list[bool] = []
        bold: list[bool] = []
        anchors: list[str] = list(self._pending_anchors)
        self._pending_anchors = []
        links: list[tuple[str, str, str]] = []
        for row in non_empty:
            merged = _merge_cells([cell.text for cell in row])
            rendered.append(merged)
            marked.append(all(cell.marked for cell in row))
            bold.append(all(cell.bold for cell in row))
            context = " ".join(merged)
            for cell in row:
                anchors.extend(cell.anchors)
                links.extend((target, text, context) for target, text in cell.links)
        html_anchor = anchors[0] if anchors else self._current_anchor
        header_rows = detect_header_rows(rendered, marked, bold)
        self.blocks.append(
            _RawBlock(
                block_type=BlockType.table,
                text=render_table_rows(rendered),
                anchors=tuple(anchors),
                html_anchor=html_anchor,
                table=TableData(cells=tuple(rendered), header_rows=header_rows),
                links=tuple(
                    BlockLink(target=target, text=normalize_text(text), context=context)
                    for target, text, context in links
                ),
                bold=all(bold),
            )
        )
        if anchors:
            self._current_anchor = anchors[-1]

    def _layout_row(self, row: list[_Cell]) -> None:
        text = normalize_text(" ".join(cell.text for cell in row))
        if not text:
            return
        anchors = list(self._pending_anchors)
        self._pending_anchors = []
        for cell in row:
            anchors.extend(cell.anchors)
        if anchors:
            self._current_anchor = anchors[-1]
        all_bold = all(cell.bold for cell in row)
        self.blocks.append(
            _RawBlock(
                block_type=BlockType.heading
                if _heading_like(text, all_bold)
                else BlockType.paragraph,
                text=text,
                anchors=tuple(anchors),
                html_anchor=self._current_anchor,
                links=tuple(
                    BlockLink(target=target, text=normalize_text(link_text), context=text)
                    for cell in row
                    for target, link_text in cell.links
                ),
                bold=all_bold,
            )
        )


def _nearest_table(element: Any) -> Any:
    parent = element.getparent()
    while parent is not None and _tag(parent) != "table":
        parent = parent.getparent()
    return parent


def _table_rows(table: Any) -> list[list[Any]]:
    rows: list[list[Any]] = []
    for row in table.iter("tr"):
        if _nearest_table(row) is not table or _DISPLAY_NONE.search(_style(row)):
            continue
        cells = [child for child in row if _tag(child) in ("td", "th")]
        rows.append(cells)
    return rows


def _cell(cell: Any) -> _Cell:
    """Inline text of one table cell; nested tables and block children are flattened."""
    row = cell.getparent()
    section = row.getparent() if row is not None else None
    marked = _tag(cell) == "th" or (section is not None and _tag(section) == "thead")
    if _DISPLAY_NONE.search(_style(cell)):
        return _Cell(text="", bold=False, marked=marked)
    parts: list[_Segment] = []
    anchors: list[str] = []
    links: list[tuple[str, str]] = []
    depth = 0
    # Stack entries: (element, exiting, bold, link_target, first_part_of_link).
    stack: list[tuple[Any, bool, bool, str | None, int]] = []

    def push_children(element: Any) -> None:
        for child in reversed(element):
            stack.append((child, False, False, None, 0))

    if cell.text:
        parts.append(_Segment(cell.text, False))
    cell_bold = _bold(cell, _tag(cell) or "")
    if cell_bold:
        depth += 1
        if parts:
            parts[0] = _Segment(parts[0].text, True)
    push_children(cell)
    while stack:
        element, exiting, bold, target, first = stack.pop()
        tag = _tag(element)
        if exiting:
            if target is not None:
                links.append((target, "".join(part.text for part in parts[first:])))
            if bold:
                depth -= 1
            if tag in _BLOCK_TAGS or tag in ("table", "br", "hr"):
                parts.append(_Segment(" ", depth > 0))
            if element.tail:
                parts.append(_Segment(element.tail, depth > 0))
            continue
        if tag is None or _dropped(element, tag):
            if element.tail:
                parts.append(_Segment(element.tail, depth > 0))
            continue
        anchors.extend(_anchor_ids(element, tag))
        is_bold = _bold(element, tag)
        if is_bold:
            depth += 1
        stack.append((element, True, is_bold, _fragment_target(element, tag), len(parts)))
        if tag in _BLOCK_TAGS:
            parts.append(_Segment(" ", depth > 0))
        if element.text:
            parts.append(_Segment(element.text, depth > 0))
        push_children(element)
    text = normalize_text("".join(part.text for part in parts))
    all_bold = bool(text) and all(part.bold for part in parts if part.text.strip())
    return _Cell(text=text, bold=all_bold, marked=marked, anchors=anchors, links=links)


def _merge_cells(cells: list[str]) -> tuple[str, ...]:
    """Drop empty cells; attach currency-symbol cells forward and ``)``/``%`` cells backward."""
    merged: list[str] = []
    carry = ""
    for cell in cells:
        if not cell:
            continue
        if cell in _PREFIX_CELLS:
            carry += cell
            continue
        if cell in _SUFFIX_CELLS and merged and not carry:
            merged[-1] = merged[-1] + cell
            continue
        merged.append(carry + cell)
        carry = ""
    if carry:
        merged.append(carry)
    return tuple(merged)


# --- decoding ------------------------------------------------------------------------------


def _codec(label: str | None) -> str | None:
    if not label:
        return None
    try:
        name = codecs.lookup(label.strip().lower()).name
    except LookupError:
        return None
    if name not in _ALLOWED_CODECS:
        return None
    return "cp1252" if name in _AS_CP1252 else name


def _strict(data: bytes, codec: str) -> str | None:
    try:
        return data.decode(codec, errors="strict")
    except (UnicodeDecodeError, LookupError):
        return None


def decode_document(data: bytes, content_type: str | None) -> tuple[str, DecodeDecision]:
    """Decode per H §1.1 and return the text with the recorded decision."""
    for bom, codec in (
        (codecs.BOM_UTF8, "utf-8-sig"),
        (codecs.BOM_UTF16_LE, "utf-16"),
        (codecs.BOM_UTF16_BE, "utf-16"),
    ):
        if data.startswith(bom):
            text = _strict(data, codec)
            if text is not None:
                return text, DecodeDecision(charset=codec, source="bom", declared=None)
    attempts: list[tuple[str | None, Literal["http_header", "meta"], str | None]] = []
    header_match = _HTTP_CHARSET.search(content_type or "")
    if header_match:
        label = header_match.group(1)
        attempts.append((_codec(label), "http_header", label[:40]))
    meta_match = _META_CHARSET.search(data[:_SNIFF_BYTES])
    if meta_match:
        label = meta_match.group(1).decode("ascii", errors="replace")
        attempts.append((_codec(label), "meta", label[:40]))
    for declared_codec, source, declared in attempts:
        if declared_codec is None:
            continue
        declared_text = _strict(data, declared_codec)
        if declared_text is not None:
            return declared_text, DecodeDecision(
                charset=declared_codec, source=source, declared=declared
            )
    declared_label = next((declared for _, _, declared in attempts if declared), None)
    for fallback in ("utf-8", "cp1252"):
        fallback_text = _strict(data, fallback)
        if fallback_text is not None:
            return fallback_text, DecodeDecision(
                charset=fallback, source="fallback", declared=declared_label
            )
    raise parse_error(
        ErrorCode.PARSE_DECODE_FAILED,
        "The document could not be decoded as text.",
        reason="no_charset_decodes",
    )


# --- public entry point ------------------------------------------------------------------------


class HtmlNormalizer:
    """``normalize(bytes) -> NormalizedDocument`` per H §1.1 (pure; no I/O)."""

    def __init__(
        self,
        *,
        version: str = NORMALIZER_VERSION,
        max_input_bytes: int = DEFAULT_MAX_INPUT_BYTES,
    ) -> None:
        if max_input_bytes < 1:
            raise ValueError("max_input_bytes must be positive")
        self.name = NORMALIZER_NAME
        self.version = version
        self._max_input_bytes = max_input_bytes

    @property
    def producer(self) -> str:
        return f"{self.name}@{self.version}"

    def config(self) -> dict[str, Any]:
        """The parameters that determine the output (hashed into ``producer_config_hash``)."""
        return {
            "schema": "normalized_document.v1",
            "heading_max_chars": HEADING_MAX_CHARS,
            "heading_max_words": HEADING_MAX_WORDS,
            "max_input_bytes": self._max_input_bytes,
        }

    def normalize(self, data: bytes, *, content_type: str | None = None) -> NormalizedDocument:
        if len(data) > self._max_input_bytes:
            raise parse_error(
                ErrorCode.PARSE_UNSUPPORTED_FORMAT,
                "The document is larger than the parser accepts.",
                reason="too_large",
                byte_size=len(data),
            )
        if data.startswith(_UNSUPPORTED_MAGIC):
            raise parse_error(
                ErrorCode.PARSE_UNSUPPORTED_FORMAT,
                "The document is not an HTML or text document.",
                reason="binary_format",
            )
        text, decision = decode_document(data, content_type)
        plain = (content_type or "").lower().startswith("text/plain") or not _HTML_MARKER.search(
            text[:_HTML_SNIFF_BYTES]
        )
        raw_blocks = _plain_blocks(text) if plain else _html_blocks(text)
        return _assemble(self.name, self.version, sha256_hex(data), decision, raw_blocks)


def _html_blocks(text: str) -> list[_RawBlock]:
    parser = etree.HTMLParser(
        no_network=True,
        remove_comments=True,
        remove_pis=True,
        huge_tree=False,
        recover=True,
        encoding="utf-8",
    )
    root: Any = None
    failed = False
    try:
        root = etree.fromstring(text.encode("utf-8"), parser)
    except (etree.LxmlError, ValueError):
        failed = True
    # huge_tree=False keeps libxml2's depth/size limits; with recover=True it would silently
    # drop what lies beyond them, so a resource-limit error refuses the document instead.
    limited = any(entry.type_name == "ERR_RESOURCE_LIMIT" for entry in parser.error_log)
    if limited:
        raise parse_error(
            ErrorCode.PARSE_UNSUPPORTED_FORMAT,
            "The document exceeds the parser's structural limits.",
            reason="resource_limit",
        )
    if failed:
        raise parse_error(
            ErrorCode.PARSE_UNSUPPORTED_FORMAT,
            "The document is not parseable HTML.",
            reason="html_parse_failed",
        )
    if root is None:
        return []
    walker = _Walker()
    walker.walk(root)
    walker.flush()
    return walker.blocks


def _plain_blocks(text: str) -> list[_RawBlock]:
    blocks: list[_RawBlock] = []
    for chunk in re.split(r"\n[ \t\r\f\v]*\n+", text.replace("\r\n", "\n")):
        normalized = normalize_text(chunk)
        if not normalized:
            continue
        heading = _heading_like(normalized, False)
        blocks.append(
            _RawBlock(
                block_type=BlockType.heading if heading else BlockType.paragraph,
                text=normalized,
            )
        )
    return blocks


def _assemble(
    name: str, version: str, source_sha256: str, decision: DecodeDecision, raw: list[_RawBlock]
) -> NormalizedDocument:
    while raw and raw[-1].block_type is BlockType.page_break:
        raw.pop()
    # Page hints: a short page-number block just before a page break labels its page.
    hints: list[str | None] = [None] * len(raw)
    page_start = 0
    for index, block in enumerate(raw):
        if block.block_type is not BlockType.page_break:
            continue
        previous = index - 1
        if previous >= page_start:
            match = _PAGE_NUMBER.match(raw[previous].text)
            if match and len(raw[previous].text) <= 15:
                label = f"page {match.group(1)} (approximate)"
                for position in range(page_start, index):
                    hints[position] = label
        page_start = index + 1
    blocks: list[NormalizedBlock] = []
    position = 0
    texts: list[str] = []
    pending_breaks: list[int] = []
    for index, block in enumerate(raw):
        if block.block_type is BlockType.page_break:
            pending_breaks.append(index)
            blocks.append(_block(index, block, 0, 0, hints[index]))
            continue
        start = position + (len(PARAGRAPH_SEPARATOR) if texts else 0)
        for break_index in pending_breaks:
            blocks[break_index] = _block(break_index, raw[break_index], start, start, None)
        pending_breaks = []
        end = start + len(block.text)
        blocks.append(_block(index, block, start, end, hints[index]))
        texts.append(block.text)
        position = end
    text = PARAGRAPH_SEPARATOR.join(texts)
    for break_index in pending_breaks:
        blocks[break_index] = _block(break_index, raw[break_index], len(text), len(text), None)
    return NormalizedDocument(
        producer_name=name,
        producer_version=version,
        source_sha256=source_sha256,
        decode=decision,
        blocks=tuple(blocks),
        text=text,
    )


def _block(index: int, raw: _RawBlock, start: int, end: int, hint: str | None) -> NormalizedBlock:
    return NormalizedBlock(
        index=index,
        block_type=raw.block_type,
        text=raw.text,
        char_start=start,
        char_end=end,
        html_anchor=raw.html_anchor,
        anchors=raw.anchors,
        level=raw.level,
        page_hint=hint,
        table=raw.table,
        links=raw.links,
        bold=raw.bold,
    )


__all__ = [
    "DEFAULT_MAX_INPUT_BYTES",
    "NORMALIZER_NAME",
    "NORMALIZER_VERSION",
    "HtmlNormalizer",
    "amount_like",
    "decode_document",
    "detect_header_rows",
    "normalize_text",
    "render_table_rows",
]
