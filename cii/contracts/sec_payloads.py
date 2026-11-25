"""Typed SEC responses (F §2.2; observed schemas E-16, E-03/E-04/E-17, E-29).

Two kinds of model live here, so that registry, xbrl and catalogue can type their signatures
without importing ``cii.sec``:

* CII's own shapes, ``ContractModel``s transcribed from F §2.2: ``SecDownload``, ``SecJson``,
  ``SecParsed``, ``FilingDocument``, ``HeaderFiler`` and ``FilingDocumentList`` (CII's parse of
  the SGML header page; F's code block declares it a ``ContractModel``).
* Tolerant mirrors of the SEC JSON documents (``SecPayloadModel``: ``extra="allow"``, not frozen,
  the real EDGAR field names as attribute names): ``SubmissionsDoc``, ``SubmissionsPage``,
  ``CompanyFactsDoc``, ``CompanyConceptDoc`` and ``FilingDirectoryIndex``. SEC may add fields at
  any time; a field CII logic cannot work without is required, so its disappearance fails loudly.

Numbers: Company Facts values are ``Decimal``. ``json.loads`` produces binary floats for
non-integer JSON numbers, so the SEC connector should parse with ``parse_float=Decimal`` (or pass
the text to ``model_validate_json`` only for values with at most 15 significant digits).
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from cii.contracts.base import ContractModel
from cii.contracts.ids import CIK, SIC, Accession, DocumentName, SecUrl, Sha256, cik10

# --- CII shapes (F §2.2) ---------------------------------------------------------------------


class SecDownload(ContractModel):
    """One HTTP response streamed to a staging file (registrable as an original artifact)."""

    url: SecUrl
    http_status: int
    retrieved_at: AwareDatetime
    etag: str | None
    last_modified: str | None
    content_type: str | None
    byte_size: int = Field(ge=0)
    sha256: Sha256
    staging_path: Path


class SecJson[T](ContractModel):
    download: SecDownload
    from_cache: bool
    snapshot_artifact_id: UUID | None  # set when the caller registers the snapshot
    parsed: T


class SecParsed[T](ContractModel):
    """A downloaded non-JSON SEC resource plus its parse."""

    download: SecDownload
    parsed: T


class FilingDocument(ContractModel):
    sequence: int
    sec_document_type: str
    file_name: DocumentName
    description: str | None


class HeaderFiler(ContractModel):
    """One ``FILER`` section of the SGML header (E-29, E-31); row of ``filing_header_filer``."""

    ordinal: int = Field(ge=1)
    cik: CIK
    conformed_name: str
    sic: SIC | None
    state_of_incorporation: str | None
    fiscal_year_end_mmdd: str | None
    form_type: str | None
    file_number: str | None
    film_number: str | None


class FilingDocumentList(ContractModel):
    """Parse of ``{accession}-index-headers.html``: SGML header plus one entry per document."""

    accession_number: Accession
    submission_type: str
    period_of_report: date | None
    filed_as_of_date: date
    date_as_of_change: date | None
    filers: list[HeaderFiler] = Field(min_length=1)  # every FILER section, in header order
    item_information: list[str]  # 8-K item descriptions when present
    documents: list[FilingDocument]


# --- Tolerant mirrors of SEC JSON ------------------------------------------------------------


class SecPayloadModel(BaseModel):
    """Base of the SEC JSON mirrors: unknown fields are kept, not rejected (F §2.2)."""

    model_config = ConfigDict(extra="allow", validate_by_name=True, validate_by_alias=True)


def _blank_to_none(value: Any) -> Any:
    return None if isinstance(value, str) and not value.strip() else value


def _normalize_cik(value: Any) -> Any:
    # Submissions returns a string, Company Facts/Concept an integer (conventions §2.1).
    if isinstance(value, str | int) and not isinstance(value, bool):
        return cik10(value)
    return value


OptionalDate = Annotated[date | None, BeforeValidator(_blank_to_none)]
OptionalText = Annotated[str | None, BeforeValidator(_blank_to_none)]


class SubmissionsAddress(SecPayloadModel):
    street1: str | None = None
    street2: str | None = None
    city: str | None = None
    stateOrCountry: str | None = None
    zipCode: str | None = None
    stateOrCountryDescription: str | None = None
    isForeignLocation: int | None = None
    foreignStateTerritory: str | None = None
    country: str | None = None
    countryCode: str | None = None


class SubmissionsAddresses(SecPayloadModel):
    mailing: SubmissionsAddress | None = None
    business: SubmissionsAddress | None = None


class SubmissionsFormerName(SecPayloadModel):
    """``formerNames[]``. ``from``/``to`` are kept as reported (ISO timestamps)."""

    name: str
    from_: str | None = Field(default=None, alias="from")
    to: str | None = None


class SubmissionsFilingRow(ContractModel):
    """One filing of a submissions document, normalized to the ``filing`` columns (E §3.4).

    Empty strings become ``None`` (conventions §4: an empty ``reportDate`` is stored as NULL),
    ``items`` is split on commas, the XBRL flags become booleans. ``primary_document`` is the name
    as reported: the registry applies ``DocumentName`` before it is ever used in a URL.
    """

    accession_number: Accession
    filing_date: date
    report_date: date | None
    acceptance_datetime_raw: str | None
    act: str | None
    form: str
    file_number: str | None
    film_number: str | None
    items: list[str]
    sec_reported_size: int | None
    is_xbrl: bool | None
    is_inline_xbrl: bool | None
    primary_document: str | None
    primary_doc_description: str | None


_REQUIRED_ARRAYS = (
    "accessionNumber",
    "filingDate",
    "reportDate",
    "form",
    "items",
    "primaryDocument",
)
_OPTIONAL_ARRAYS = (
    "acceptanceDateTime",
    "act",
    "fileNumber",
    "filmNumber",
    "size",
    "isXBRL",
    "isInlineXBRL",
    "primaryDocDescription",
)


class SubmissionsRecent(SecPayloadModel):
    """``filings.recent``: one parallel array per column, all of the same length.

    Required arrays are the ones the registry and availability rules cannot work without; the
    others are ``None`` when SEC does not send them.
    """

    accessionNumber: list[str]
    filingDate: list[str]
    reportDate: list[str | None]
    form: list[str]
    items: list[str | None]
    primaryDocument: list[str | None]
    acceptanceDateTime: list[str | None] | None = None
    act: list[str | None] | None = None
    fileNumber: list[str | None] | None = None
    filmNumber: list[str | None] | None = None
    size: list[int | None] | None = None
    isXBRL: list[int | None] | None = None
    isInlineXBRL: list[int | None] | None = None
    primaryDocDescription: list[str | None] | None = None

    def _array_lengths(self) -> dict[str, int]:
        lengths = {name: len(getattr(self, name)) for name in _REQUIRED_ARRAYS}
        for name in _OPTIONAL_ARRAYS:
            values = getattr(self, name)
            if values is not None:
                lengths[name] = len(values)
        return lengths

    def _require_aligned(self) -> int:
        lengths = self._array_lengths()
        if len(set(lengths.values())) > 1:
            detail = ", ".join(f"{name}={count}" for name, count in sorted(lengths.items()))
            raise ValueError(f"submissions parallel arrays have unequal lengths: {detail}")
        return lengths["accessionNumber"]

    @model_validator(mode="after")
    def _check_parallel_arrays(self) -> SubmissionsRecent:
        self._require_aligned()
        return self

    def __len__(self) -> int:
        return len(self.accessionNumber)

    def rows(self) -> Iterator[SubmissionsFilingRow]:
        """One typed row per filing, in document order.

        Raises ``ValueError`` before yielding anything when the parallel arrays have unequal
        lengths (the model is mutable, so this is checked again here), and when a row does not
        satisfy the ``SubmissionsFilingRow`` types (pydantic's ``ValidationError`` is a
        ``ValueError``).
        """
        count = self._require_aligned()
        return self._iter_rows(count)

    def _iter_rows(self, count: int) -> Iterator[SubmissionsFilingRow]:
        def at(values: list[Any] | None, index: int) -> Any:
            return None if values is None else _blank_to_none(values[index])

        for i in range(count):
            items = at(self.items, i)
            yield SubmissionsFilingRow(
                accession_number=self.accessionNumber[i],
                filing_date=date.fromisoformat(self.filingDate[i]),
                report_date=at(self.reportDate, i),
                acceptance_datetime_raw=at(self.acceptanceDateTime, i),
                act=at(self.act, i),
                form=self.form[i],
                file_number=at(self.fileNumber, i),
                film_number=at(self.filmNumber, i),
                items=[part.strip() for part in items.split(",") if part.strip()] if items else [],
                sec_reported_size=at(self.size, i),
                is_xbrl=_flag(at(self.isXBRL, i)),
                is_inline_xbrl=_flag(at(self.isInlineXBRL, i)),
                primary_document=at(self.primaryDocument, i),
                primary_doc_description=at(self.primaryDocDescription, i),
            )


def _flag(value: int | None) -> bool | None:
    return None if value is None else bool(value)


class SubmissionsPage(SubmissionsRecent):
    """A ``filings.files[]`` page (``CIK##########-submissions-NNN.json``).

    The same parallel arrays as ``filings.recent``, at the top level of the document.
    """


class SubmissionsFile(SecPayloadModel):
    """``filings.files[]``: an older page of filings, fetched by ``name``."""

    name: str
    filingCount: int | None = None
    filingFrom: OptionalDate = None
    filingTo: OptionalDate = None


class SubmissionsFilings(SecPayloadModel):
    recent: SubmissionsRecent
    files: list[SubmissionsFile] = Field(default_factory=list)


class SubmissionsDoc(SecPayloadModel):
    """``https://data.sec.gov/submissions/CIK##########.json`` (E-16). ``cik`` is ``cik10``."""

    cik: CIK
    name: str
    filings: SubmissionsFilings
    entityType: str | None = None
    sic: OptionalText = None
    sicDescription: OptionalText = None
    tickers: list[str] = Field(default_factory=list)
    exchanges: list[str | None] = Field(default_factory=list)
    category: OptionalText = None
    fiscalYearEnd: OptionalText = None
    stateOfIncorporation: OptionalText = None
    stateOfIncorporationDescription: OptionalText = None
    addresses: SubmissionsAddresses | None = None
    formerNames: list[SubmissionsFormerName] = Field(default_factory=list)

    _cik10 = field_validator("cik", mode="before")(_normalize_cik)


class CompanyFactItem(SecPayloadModel):
    """One reported value: ``units.{unit}[]`` (H §10.1). ``start`` is absent for instants."""

    end: date
    val: Decimal
    accn: str
    form: str
    filed: date
    start: date | None = None
    fy: int | None = None
    fp: str | None = None
    frame: str | None = None


class CompanyFactsConcept(SecPayloadModel):
    """``facts.{taxonomy}.{tag}``."""

    units: dict[str, list[CompanyFactItem]]
    label: str | None = None
    description: str | None = None


class CompanyFactsDoc(SecPayloadModel):
    """``https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json``. ``cik`` is ``cik10``."""

    cik: CIK
    facts: dict[str, dict[str, CompanyFactsConcept]]  # taxonomy -> tag -> concept
    entityName: str | None = None

    _cik10 = field_validator("cik", mode="before")(_normalize_cik)


class CompanyConceptDoc(SecPayloadModel):
    """``.../api/xbrl/companyconcept/CIK##########/{taxonomy}/{tag}.json`` (E-17)."""

    cik: CIK
    taxonomy: str
    tag: str
    units: dict[str, list[CompanyFactItem]]
    label: str | None = None
    description: str | None = None
    entityName: str | None = None

    _cik10 = field_validator("cik", mode="before")(_normalize_cik)


class FilingDirectoryItem(SecPayloadModel):
    """One file of an accession directory (``index.json``): no SEC document types here."""

    name: str
    type: str | None = None
    size: OptionalText = None
    last_modified: str | None = Field(default=None, alias="last-modified")


class FilingDirectory(SecPayloadModel):
    name: str
    item: list[FilingDirectoryItem]
    parent_dir: str | None = Field(default=None, alias="parent-dir")


class FilingDirectoryIndex(SecPayloadModel):
    """``/Archives/edgar/data/{cik_int}/{accession_nodash}/index.json`` (optional, F §2.2)."""

    directory: FilingDirectory


__all__ = [
    "CompanyConceptDoc",
    "CompanyFactItem",
    "CompanyFactsConcept",
    "CompanyFactsDoc",
    "FilingDirectory",
    "FilingDirectoryIndex",
    "FilingDirectoryItem",
    "FilingDocument",
    "FilingDocumentList",
    "HeaderFiler",
    "SecDownload",
    "SecJson",
    "SecParsed",
    "SecPayloadModel",
    "SubmissionsAddress",
    "SubmissionsAddresses",
    "SubmissionsDoc",
    "SubmissionsFile",
    "SubmissionsFilingRow",
    "SubmissionsFilings",
    "SubmissionsFormerName",
    "SubmissionsPage",
    "SubmissionsRecent",
]
