"""Distinct companies among catalogued SEC issuers: one definition for coverage and research scope.

Several SEC registrants can be one underlying company. Two issuers are treated as one company when,
and only when, one of these confirmed sources says so:

1. **Co-registrants.** Both are filers of the same 10-K accession: one combined annual report (Dow
   Inc. and The Dow Chemical Company; Corteva, Inc. and EIDP, Inc.; Huntsman Corporation and
   Huntsman International LLC). The SEC header of the filing is the evidence. The first filer the
   header names represents the company.
2. **An approved relationship** in ``config/issuer_relationships.v1.csv``: a parent and a subsidiary
   or controlled entity that files its own 10-K, recorded with a quote from an SEC filing (Union
   Carbide and The Dow Chemical Company). The parent (``object_cik``) represents the company.
3. **A confirmed ``cii.issuer_relationship`` record** of type ``co_registrant_with`` or
   ``duplicate_of``. The object of the record represents the company.

Nothing else makes two issuers one company: not a similar name, not a ``proposed`` or ``rejected``
record, and not a ``subsidiary_of`` (or any other) record in the database. A subsidiary is a
distinct company unless the approved relationships file says otherwise.

Grouping never removes an issuer, a filing or a filing's issuer links. It only says which issuers are
one company, so that a company is counted once (coverage) and occupies one research-scope position
(``cii.catalogue.query``); evidence and citations stay with the issuer and the filing they come from.
"""

from __future__ import annotations

import csv
from collections import defaultdict
from collections.abc import Hashable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from uuid import UUID

from cii.catalogue.models import RelationshipRecord
from cii.catalogue.rules import CONFIG_DIR
from cii.contracts.enums import RelationshipStatus, RelationshipType

APPROVED_RELATIONSHIPS_FILE = CONFIG_DIR / "issuer_relationships.v1.csv"
# Database relationship types that mean "the same company" once confirmed. ``subsidiary_of``,
# ``successor_of``, ``spun_off_from`` and ``merged_into`` describe distinct companies.
SAME_COMPANY_RECORD_TYPES = frozenset(
    {RelationshipType.co_registrant_with, RelationshipType.duplicate_of}
)
_NO_ORDINAL = 99  # a filer without a header ordinal sorts after every named one


@dataclass(frozen=True)
class ApprovedRelationship:
    """One row of ``config/issuer_relationships.v1.csv``: ``subject_cik`` is part of ``object_cik``."""

    subject_cik: str
    object_cik: str
    relationship_type: str
    evidence_url: str
    evidence_quote: str


def load_approved_relationships(path: Path | None = None) -> tuple[ApprovedRelationship, ...]:
    """The approved same-company relationships (empty when the file does not exist)."""
    source = path or APPROVED_RELATIONSHIPS_FILE
    if not source.is_file():
        return ()
    with source.open(encoding="utf-8", newline="") as handle:
        return tuple(
            ApprovedRelationship(
                subject_cik=row["subject_cik"].strip().zfill(10),
                object_cik=row["object_cik"].strip().zfill(10),
                relationship_type=row["relationship_type"].strip(),
                evidence_url=row["evidence_url"].strip(),
                evidence_quote=row["evidence_quote"].strip(),
            )
            for row in csv.DictReader(handle)
            if (row.get("subject_cik") or "").strip()
        )


@dataclass(frozen=True)
class FilerOfFiling[K: Hashable]:
    """One issuer's link to one 10-K (a ``filing_issuer`` row): the input of co-registrant links."""

    accession_number: str
    filing_date: date
    issuer: K
    header_filer_ordinal: int | None


@dataclass(frozen=True)
class SameCompanyLink[K: Hashable]:
    """``fold`` is the same company as ``keep``; ``keep`` represents it. ``basis`` and ``evidence``
    say why (``co_registrant`` and the shared accession, or the relationship and its quote)."""

    keep: K
    fold: K
    basis: str
    evidence: str


def co_registrant_links[K: Hashable](
    filers: Iterable[FilerOfFiling[K]], cik_of: Mapping[K, str]
) -> list[SameCompanyLink[K]]:
    """Links between issuers of ``cik_of`` that file the same 10-K, latest combined report first.

    Within one report the first filer named in its SEC header represents the company (CIK breaks a
    tie). Issuers outside ``cik_of`` are ignored.
    """
    ordinals: dict[str, dict[K, int]] = defaultdict(dict)
    dates: dict[str, date] = {}
    for filer in filers:
        if filer.issuer not in cik_of:
            continue
        ordinals[filer.accession_number][filer.issuer] = filer.header_filer_ordinal or _NO_ORDINAL
        dates[filer.accession_number] = filer.filing_date
    links: list[SameCompanyLink[K]] = []
    for accession in sorted(ordinals, key=lambda a: (dates[a], a), reverse=True):
        by_issuer = ordinals[accession]
        if len(by_issuer) < 2:
            continue
        keep, *others = sorted(by_issuer, key=lambda i: (by_issuer[i], cik_of[i]))
        links.extend(
            SameCompanyLink(
                keep=keep,
                fold=other,
                basis="co_registrant",
                evidence=f"files the same 10-K ({accession}, filed {dates[accession]})",
            )
            for other in others
        )
    return links


def approved_links[K: Hashable](
    relationships: Iterable[ApprovedRelationship], issuer_by_cik: Mapping[str, K]
) -> list[SameCompanyLink[K]]:
    """Links for the approved relationships whose two issuers are both in ``issuer_by_cik``."""
    links: list[SameCompanyLink[K]] = []
    for rel in relationships:
        subject, obj = issuer_by_cik.get(rel.subject_cik), issuer_by_cik.get(rel.object_cik)
        if subject is None or obj is None or subject == obj:
            continue
        links.append(
            SameCompanyLink(
                keep=obj,
                fold=subject,
                basis=rel.relationship_type,
                evidence=f'"{rel.evidence_quote}" ({rel.evidence_url})',
            )
        )
    return links


def confirmed_record_links(
    records: Iterable[RelationshipRecord], issuers: Iterable[UUID]
) -> list[SameCompanyLink[UUID]]:
    """Links for confirmed same-company database records between issuers of ``issuers``.

    A ``proposed`` or ``rejected`` record, and a record of any type outside
    ``SAME_COMPANY_RECORD_TYPES``, links nothing.
    """
    known = set(issuers)
    links: list[SameCompanyLink[UUID]] = []
    for rec in sorted(records, key=lambda r: (r.recorded_at, str(r.relationship_id))):
        if rec.status is not RelationshipStatus.confirmed:
            continue
        if rec.relationship_type not in SAME_COMPANY_RECORD_TYPES:
            continue
        subject, obj = rec.subject_issuer_id, rec.object_issuer_id
        if subject not in known or obj not in known:
            continue
        links.append(
            SameCompanyLink(
                keep=obj,
                fold=subject,
                basis=rec.relationship_type.value,
                evidence=f"confirmed relationship record {rec.relationship_id}",
            )
        )
    return links


class CompanyGroups[K: Hashable]:
    """Union-find over issuers. The root of a group is the issuer that represents the company."""

    def __init__(self, issuers: Iterable[K]) -> None:
        self._parent: dict[K, K] = {issuer: issuer for issuer in issuers}

    def company_of(self, issuer: K) -> K:
        """The issuer that represents ``issuer``'s company (``issuer`` itself when it stands alone)."""
        if issuer not in self._parent:
            return issuer
        root = issuer
        while self._parent[root] != root:
            root = self._parent[root]
        while self._parent[issuer] != root:  # path compression
            self._parent[issuer], issuer = root, self._parent[issuer]
        return root

    def add(self, link: SameCompanyLink[K]) -> bool:
        """Join ``link.fold``'s company to ``link.keep``'s; False when they were already one."""
        if link.keep not in self._parent or link.fold not in self._parent:
            return False
        keep, fold = self.company_of(link.keep), self.company_of(link.fold)
        if keep == fold:
            return False
        self._parent[fold] = keep
        return True

    def mapping(self) -> dict[K, K]:
        """Every issuer and the issuer that represents its company."""
        return {issuer: self.company_of(issuer) for issuer in list(self._parent)}


def group_companies[K: Hashable](
    issuers: Iterable[K], links: Iterable[SameCompanyLink[K]]
) -> tuple[dict[K, K], list[SameCompanyLink[K]]]:
    """``(company_of, applied)``: each issuer's representative, and the links that joined two
    companies (in order; a link between issuers already grouped is not repeated)."""
    groups: CompanyGroups[K] = CompanyGroups(issuers)
    applied = [link for link in links if groups.add(link)]
    return groups.mapping(), applied


__all__ = [
    "APPROVED_RELATIONSHIPS_FILE",
    "SAME_COMPANY_RECORD_TYPES",
    "ApprovedRelationship",
    "CompanyGroups",
    "FilerOfFiling",
    "SameCompanyLink",
    "approved_links",
    "co_registrant_links",
    "confirmed_record_links",
    "group_companies",
    "load_approved_relationships",
]
