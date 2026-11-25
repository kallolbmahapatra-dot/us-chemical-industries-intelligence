"""Build the Qdrant ``payload.v1`` of one canonical chunk (AMB-08 D01-D04, D09-D11; H §4.2).

Inputs are registry and ingestion data only: the ``Chunk`` row, its ``ChunkText`` (from the
chunk-set artifact), the ``Filing`` with its verified header, the catalogued issuers linked to
the filing (``FilingIssuerLinks``) and the chunk's own document URL, which the caller builds with
``cii.sec``'s ``SecUrls`` from the filing's VERIFIED ``archive_cik`` (G §2.1).

Guarantees
    * ``text`` is the verbatim chunk text and ``text_sha256`` must equal the registry's
      ``document_chunk.text_sha256``; ``lexical_text`` is the embed text (contextual header +
      text for C2/C3) with ``embed_text_sha256`` checked the same way (D09).
    * ``issuer_ids`` are every linked catalogued issuer, ordered by header-filer ordinal then
      CIK, with ``ciks`` aligned; ``issuer_names`` are the header filer names in header order.
    * ``report_period_end_int`` and ``fiscal_year`` are omitted when unknown (D02, D11);
      ``fiscal_year`` follows ``cii.indexing.fiscal_year``.
    * A chunk whose filing has no verified archive CIK, no linked issuer, or whose text does not
      match its hashes raises ``PayloadBuildError`` with a reason code; nothing is guessed.
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from pydantic import ValidationError

from cii.contracts.documents import Chunk, ChunkText
from cii.contracts.enums import ArchiveCikStatus, DocStatus
from cii.contracts.filing import Filing
from cii.contracts.ids import sha256_hex
from cii.contracts.payload import PayloadV1, yyyymmdd
from cii.indexing.fiscal_year import derive_fiscal_year, single_fye


class PayloadBuildError(ValueError):
    """A chunk that cannot be given a valid payload; ``reason`` is a short reason code."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def fiscal_year_for(filing: Filing) -> int | None:
    """D11: derived from form family, report date and the VERIFIED header's FYE."""
    if filing.archive_cik_status is not ArchiveCikStatus.verified or not filing.header_filers:
        return None
    return derive_fiscal_year(
        form=filing.form,
        form_family=filing.form_family,
        report_date=filing.report_date,
        fiscal_year_end=single_fye(filer.fiscal_year_end_mmdd for filer in filing.header_filers),
    )


def ordered_issuers(filing: Filing, issuer_ids: Sequence[UUID]) -> tuple[list[UUID], list[str]]:
    """``issuer_ids`` and aligned ``ciks`` ordered by header ordinal (nulls last), then CIK."""
    wanted = set(issuer_ids)
    if not wanted:
        raise PayloadBuildError("issuer_links_missing")
    links = {link.issuer_id: link for link in filing.linked_issuers}
    if not wanted <= set(links):
        raise PayloadBuildError("issuer_cik_unknown")
    ordered = sorted(
        (links[issuer] for issuer in wanted),
        key=lambda link: (
            link.header_filer_ordinal is None,
            link.header_filer_ordinal or 0,
            link.cik,
        ),
    )
    return [link.issuer_id for link in ordered], [link.cik for link in ordered]


def build_payload(
    *,
    chunk: Chunk,
    text: ChunkText,
    filing: Filing,
    issuer_ids: Sequence[UUID],
    document_url: str,
    doc_status: DocStatus = DocStatus.active,
) -> PayloadV1:
    if text.chunk_id != chunk.chunk_id:
        raise PayloadBuildError("chunk_text_mismatch")
    if chunk.filing_id != filing.filing_id:
        raise PayloadBuildError("filing_mismatch")
    if sha256_hex(text.text) != chunk.text_sha256:
        raise PayloadBuildError("text_hash_mismatch")
    if sha256_hex(text.embed_text) != chunk.embed_text_sha256:
        raise PayloadBuildError("embed_text_hash_mismatch")
    if (
        filing.archive_cik_status is not ArchiveCikStatus.verified
        or filing.archive_cik is None
        or filing.sec_filing_index_url is None
    ):
        raise PayloadBuildError("archive_cik_unverified")
    ids, ciks = ordered_issuers(filing, issuer_ids)
    names = [
        filer.conformed_name for filer in sorted(filing.header_filers, key=lambda f: f.ordinal)
    ]
    try:
        return PayloadV1(
            chunk_id=chunk.chunk_id,
            filing_id=filing.filing_id,
            normalized_artifact_id=chunk.normalized_artifact_id,
            issuer_ids=ids,
            ciks=ciks,
            issuer_names=names or None,
            archive_cik=filing.archive_cik,
            accession_number=filing.accession_number,
            form=filing.form,
            form_family=filing.form_family,
            is_amendment=filing.is_amendment,
            filing_date_int=yyyymmdd(filing.filing_date),
            report_period_end_int=yyyymmdd(filing.report_date) if filing.report_date else None,
            fiscal_year=fiscal_year_for(filing),
            section_code=chunk.locator.section_code,
            content_type=chunk.content_type,
            chunker_id=chunk.chunker_id,
            locator=chunk.locator,
            text=text.text,
            text_sha256=chunk.text_sha256,
            lexical_text=text.embed_text,
            embed_text_sha256=chunk.embed_text_sha256,
            sec_document_url=document_url,
            sec_filing_index_url=filing.sec_filing_index_url,
            doc_status=doc_status,
        )
    except ValidationError:
        error = PayloadBuildError("payload_invalid")
    raise error


__all__ = ["PayloadBuildError", "build_payload", "fiscal_year_for", "ordered_issuers"]
