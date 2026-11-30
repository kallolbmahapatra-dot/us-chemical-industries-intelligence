"""Read views behind the canonical public API v1 (ADR-0018; F §2.10).

The canonical contract (``docs/api/cii-api-v1.yaml``) asks for a few views the per-issuer facades of
``cii.app_services.catalogue`` do not assemble: the whole catalogue with its issuer records (for the
explorer, its facets and the dashboard counts), filings across issuers, one filing's artifacts and
parsed sections, a bounded section excerpt (A7), the latest background jobs, and the effective D-04
research scope. ``PublicReadService`` gathers them from the existing domain services. It contains no
domain rule of its own: readiness is ``cii.catalogue``'s rule, ordering is ``order_research_ready``,
section text is the stored chunk text, and every identifier it returns is a stored one.

The HTTP layer (``cii.api.public_v1``) turns these domain values into the wire models; nothing here
knows the wire format. Every method reads; none writes, enqueues or calls SEC or a model.

Scale. The catalogue is small (SIC 2800-2899 without pharmaceuticals: a few hundred issuers), so
the catalogue views read it whole and filter in memory, exactly as the catalogue read model does.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import cast
from uuid import UUID

from cii.catalogue.api import CatalogueQuery
from cii.catalogue.query import is_research_ready
from cii.contracts.app_views import CatalogueSearch, IssuerProfile
from cii.contracts.completeness import IndexCompleteness
from cii.contracts.documents import Chunk, DocumentSection
from cii.contracts.enums import (
    ArtifactType,
    BusinessCategory,
    FormFamily,
    IndustryClassification,
    PublishedTier,
    StageStatus,
)
from cii.contracts.errors import CIIError
from cii.contracts.facts import FactQuery
from cii.contracts.filing import Filing, FilingQuery, SourceArtifact
from cii.contracts.issuer import CatalogueEntry
from cii.contracts.jobs import JobStatusView
from cii.ingestion.api import ChunkQuery, ChunkTextReader
from cii.platform.jobs.queue import JobQueue
from cii.registry.api import ArtifactRegistry, FilingRegistry
from cii.registry.models import FilingRollup, FormRollup, unindexed_processing_of
from cii.xbrl.api import FactService

_log = logging.getLogger(__name__)

# Every classification a visitor may see (``excluded`` issuers never reach the public API).
PUBLIC_CLASSIFICATIONS: tuple[IndustryClassification, ...] = (
    IndustryClassification.core,
    IndustryClassification.adjacent,
    IndustryClassification.review_required,
)
_PAGE = 200
# The chunker whose chunks are cited (the serving index is built from it); others are fallbacks.
PREFERRED_CHUNKERS: tuple[str, ...] = (
    "c2_section_recursive_v1",
    "c3_section_paragraph_table_v1",
    "c1_fixed_window_v1",
)
SECTION_EXCERPT_MAX_CHARS = 6000


@dataclass(frozen=True, slots=True)
class SectionSummary:
    section: DocumentSection
    chunk_count: int


@dataclass(frozen=True, slots=True)
class SectionText:
    section: DocumentSection
    text: str
    truncated: bool
    chunk_ids: tuple[UUID, ...]


class PublicReadService:
    def __init__(
        self,
        catalogue: CatalogueQuery,
        filings: FilingRegistry,
        artifacts: ArtifactRegistry,
        documents: ChunkQuery | None,
        chunk_texts: ChunkTextReader | None,
        jobs: JobQueue,
        facts: FactService | None = None,
        completeness: Callable[[Sequence[UUID]], Mapping[UUID, IndexCompleteness]] | None = None,
    ) -> None:
        self._catalogue = catalogue
        self._filings = filings
        self._artifacts = artifacts
        self._documents = documents
        self._chunk_texts = chunk_texts
        self._jobs = jobs
        self._facts = facts
        self._completeness = completeness

    # --- index completeness (serving index chunk entries) ----------------------------------------

    def index_completeness(self, filings: Sequence[Filing]) -> dict[UUID, IndexCompleteness]:
        """Completeness of the filings that reached the index stage (others are not started)."""
        if self._completeness is None:
            return {}
        reached = [f.filing_id for f in filings if f.stage_status.index is not StageStatus.not_requested]
        if not reached:
            return {}
        try:
            return dict(self._completeness(reached))
        except CIIError:
            _log.warning("index completeness unavailable")
            return {}

    # --- catalogue ------------------------------------------------------------------------------

    def discovered_count(self) -> int:
        """Every issuer discovery has found, including the inactive and excluded ones no page lists."""
        return self._catalogue.discovered_count()

    def entries(self) -> list[CatalogueEntry]:
        """Every active, evaluated issuer of a public classification, any domicile and tier."""
        found: list[CatalogueEntry] = []
        page = 1
        while True:
            result = self._catalogue.search(
                CatalogueSearch(
                    classifications=list(PUBLIC_CLASSIFICATIONS),
                    business_categories=list(BusinessCategory),
                    include_foreign_domiciled=True,
                    tiers=list(PublishedTier),
                    page=page,
                    page_size=_PAGE,
                )
            )
            # Defence in depth: never rely on the search filter alone to hide excluded issuers.
            found.extend(e for e in result.items if e.classification in PUBLIC_CLASSIFICATIONS)
            if page * _PAGE >= result.total or not result.items:
                return found
            page += 1

    def matching_ciks(self, text: str) -> set[str]:
        """CIKs the catalogue's own name, former-name, ticker and CIK matching finds for ``text``."""
        found: set[str] = set()
        page = 1
        while True:
            result = self._catalogue.search(
                CatalogueSearch(
                    text=text[:100],
                    classifications=list(PUBLIC_CLASSIFICATIONS),
                    business_categories=list(BusinessCategory),
                    include_foreign_domiciled=True,
                    tiers=list(PublishedTier),
                    page=page,
                    page_size=_PAGE,
                )
            )
            found.update(e.issuer.cik for e in result.items)
            if page * _PAGE >= result.total or not result.items:
                return found
            page += 1

    def profile(self, issuer_id: UUID) -> IssuerProfile:
        return self._catalogue.get_profile(issuer_id)

    def entry(self, issuer_id: UUID) -> CatalogueEntry:
        return self._catalogue.get_entry(issuer_id)

    @staticmethod
    def research_ready(entry: CatalogueEntry) -> bool:
        """The catalogue's rule (glossary §7): selectable and at least one indexed filing."""
        return is_research_ready(entry)

    def research_ready_scope(self, selected: Sequence[UUID], *, limit: int) -> list[CatalogueEntry]:
        """ADR-0017 D-04: selected research-ready issuers first, then recency, then CIK."""
        return self._catalogue.research_ready_scope(list(selected), limit=limit)

    # --- filings --------------------------------------------------------------------------------

    def filings(
        self,
        *,
        issuer_ids: Sequence[UUID] = (),
        form_families: Sequence[FormFamily] | None = None,
        filed_from: date | None = None,
        filed_to: date | None = None,
    ) -> list[Filing]:
        """Registered filings, newest first (filing date, then accession)."""
        filings = self._filings.list_filings(
            FilingQuery(
                issuer_ids=list(issuer_ids),
                form_families=list(form_families) if form_families else None,
                filing_date_from=filed_from,
                filing_date_to=filed_to,
            )
        )
        return sorted(filings, key=lambda f: (f.filing_date, f.accession_number), reverse=True)

    def filing_page(
        self,
        *,
        issuer_ids: Sequence[UUID] = (),
        form_families: Sequence[FormFamily] | None = None,
        forms: Sequence[str] | None = None,
        filed_from: date | None = None,
        filed_to: date | None = None,
        index_requested: bool | None = None,
        unindexed_processing: Sequence[str] | None = None,
        offset: int = 0,
        limit: int = 100,
        with_total: bool = True,
    ) -> tuple[int | None, list[Filing]]:
        """``(total, page)`` of ``filings`` narrowed by the ``FilingSlice`` filters, in the store.

        Live acceptance 2026-11-30: listing every registered filing (27,981 on production) to show
        one page ran the 512 MiB instance out of memory. Registries without store-side paging
        (test doubles) are paged here from ``filings``, with the same result. ``total`` is ``None``
        when ``with_total`` is false.
        """
        query = FilingQuery(
            issuer_ids=list(issuer_ids),
            form_families=list(form_families) if form_families else None,
            filing_date_from=filed_from,
            filing_date_to=filed_to,
        )
        narrow = {"forms": forms, "index_requested": index_requested, "unindexed_processing": unindexed_processing}
        page = getattr(self._filings, "page_filings", None)
        count = getattr(self._filings, "count_filings", None)
        if page is not None and count is not None:
            total = int(count(query, **narrow)) if with_total else None
            return total, list(page(query, offset=offset, limit=limit, **narrow))
        rows = [
            f
            for f in self.filings(
                issuer_ids=issuer_ids, form_families=form_families, filed_from=filed_from, filed_to=filed_to
            )
            if _in_slice(f, forms, index_requested, unindexed_processing)
        ]
        return (len(rows) if with_total else None), rows[offset : offset + limit]

    def filing_rollup(self, issuer_ids: Sequence[UUID]) -> FilingRollup:
        """Per-form dashboard counts over the filings linked to ``issuer_ids`` (see ``FilingRollup``)."""
        rollup = getattr(self._filings, "form_rollup", None)
        if rollup is not None:
            return cast(FilingRollup, rollup(list(issuer_ids)))
        wanted = set(issuer_ids)
        filings: dict[str, int] = {}
        indexed: dict[str, int] = {}
        ciks: dict[str, set[str]] = {}
        parsed: set[str] = set()
        for f in self.filings(issuer_ids=list(issuer_ids)) if wanted else []:
            linked = {link.cik for link in f.linked_issuers if link.issuer_id in wanted}
            filings[f.form] = filings.get(f.form, 0) + 1
            indexed[f.form] = indexed.get(f.form, 0) + (1 if f.stage_status.index is StageStatus.succeeded else 0)
            ciks.setdefault(f.form, set()).update(linked)
            if f.stage_status.parse is StageStatus.succeeded:
                parsed |= linked
        return FilingRollup(
            forms=tuple(FormRollup(k, filings[k], indexed[k], frozenset(ciks[k])) for k in sorted(filings)),
            parsed_ciks=frozenset(parsed),
        )

    def filing(self, accession: str) -> Filing | None:
        try:
            return self._filings.get_filing(accession)
        except CIIError:
            return None

    def artifacts(self, filing_id: UUID) -> list[SourceArtifact]:
        return self._artifacts.find(filing_id=filing_id)

    def xbrl_fact_count(self, filing: Filing, issuer_id: UUID) -> int | None:
        """Company Facts values loaded for this filing's accession; ``None`` when not knowable."""
        if self._facts is None:
            return None
        try:
            facts = self._facts.query(FactQuery(issuer_id=issuer_id))
        except CIIError:
            return None
        return sum(1 for fact in facts if fact.accession_number == filing.accession_number)

    @staticmethod
    def has_xbrl_instance(artifacts: Sequence[SourceArtifact]) -> bool:
        return any(a.artifact_type is ArtifactType.xbrl_instance for a in artifacts)

    # --- sections and chunks --------------------------------------------------------------------

    def _chunker_for(self, filing: Filing) -> str | None:
        produced = list(filing.processing_versions.chunkers)
        for chunker in PREFERRED_CHUNKERS:
            if chunker in produced:
                return chunker
        return produced[0] if produced else None

    def _chunks(self, filing: Filing) -> list[Chunk]:
        chunker = self._chunker_for(filing)
        if self._documents is None or chunker is None:
            return []
        try:
            return self._documents.chunks_for_filing(filing.filing_id, chunker)
        except CIIError:
            return []

    def sections(self, filing: Filing) -> tuple[list[SectionSummary], int]:
        """Parsed sections with their chunk counts, and the filing's chunk count."""
        if self._documents is None:
            return [], 0
        try:
            sections = self._documents.sections_for_filing(filing.filing_id)
        except CIIError:
            return [], 0
        chunks = self._chunks(filing)
        counts: dict[UUID, int] = {}
        for chunk in chunks:
            counts[chunk.section_id] = counts.get(chunk.section_id, 0) + 1
        ordered = sorted(sections, key=lambda s: s.ordinal)
        return [SectionSummary(s, counts.get(s.section_id, 0)) for s in ordered], len(chunks)

    def section_text(
        self, filing: Filing, section_id: UUID, *, max_chars: int = SECTION_EXCERPT_MAX_CHARS
    ) -> SectionText | None:
        """The stored text of one parsed section, bounded (A7: a real section id, never invented).

        The text is the concatenation of the section's stored chunk texts in order, so it is
        exactly what retrieval and citations quote. ``None`` when the section does not belong to
        the filing or its text cannot be read.
        """
        if self._documents is None or self._chunk_texts is None:
            return None
        try:
            sections = self._documents.sections_for_filing(filing.filing_id)
        except CIIError:
            return None
        section = next((s for s in sections if s.section_id == section_id), None)
        if section is None:
            return None
        chunks = sorted(
            (c for c in self._chunks(filing) if c.section_id == section_id),
            key=lambda c: c.ordinal_in_section,
        )
        if not chunks:
            return SectionText(section=section, text="", truncated=False, chunk_ids=())
        try:
            texts = {t.chunk_id: t.text for t in self._chunk_texts.read([c.chunk_id for c in chunks])}
        except CIIError:
            _log.warning("section text unavailable filing_id=%s", filing.filing_id)
            return None
        parts: list[str] = []
        used: list[UUID] = []
        size = 0
        truncated = False
        for chunk in chunks:
            text = texts.get(chunk.chunk_id, "").strip()
            if not text:
                continue
            room = max_chars - size - (2 if parts else 0)
            if room <= 0:
                truncated = True
                break
            if len(text) > room:
                parts.append(text[:room].rstrip())
                used.append(chunk.chunk_id)
                truncated = True
                break
            parts.append(text)
            used.append(chunk.chunk_id)
            size += len(text) + (2 if len(parts) > 1 else 0)
        return SectionText(
            section=section, text="\n\n".join(parts), truncated=truncated, chunk_ids=tuple(used)
        )

    def chunk_sections(self, chunk_ids: Sequence[UUID]) -> dict[UUID, UUID]:
        """Stored section id of each chunk (citation locators point at real sections only)."""
        if self._documents is None or not chunk_ids:
            return {}
        try:
            return {c.chunk_id: c.section_id for c in self._documents.get_chunks(list(chunk_ids))}
        except CIIError:
            return {}

    # --- jobs -----------------------------------------------------------------------------------

    def recent_jobs(self, *, limit: int = 50) -> list[JobStatusView]:
        """The most recent background jobs of every requester (no requester identity is exposed)."""
        try:
            return self._jobs.list_jobs(limit=limit)
        except CIIError:
            return []



def _in_slice(
    f: Filing,
    forms: Sequence[str] | None,
    index_requested: bool | None,
    unindexed_processing: Sequence[str] | None,
) -> bool:
    """``FilingSlice`` semantics on a ``Filing`` (registries without store-side paging)."""
    stages = f.stage_status
    requested = stages.index is not StageStatus.not_requested
    if forms is not None and f.form not in forms:
        return False
    if index_requested is not None and requested != index_requested:
        return False
    return (
        unindexed_processing is None
        or requested
        or unindexed_processing_of(stages.fetch, stages.parse, stages.validate) in unindexed_processing
    )

__all__ = [
    "PREFERRED_CHUNKERS",
    "PUBLIC_CLASSIFICATIONS",
    "SECTION_EXCERPT_MAX_CHARS",
    "PublicReadService",
    "SectionSummary",
    "SectionText",
]
