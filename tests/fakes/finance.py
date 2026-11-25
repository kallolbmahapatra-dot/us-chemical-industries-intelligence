"""Fakes of the ports ``cii.finance`` uses: ``FactService``, ``FactSelector``, ``FilingRegistry``.

Synthetic data only. ``FakeFactSelector`` implements the H §10.6 selection pseudocode literally
(candidates by tag precedence + variants, group unit, no dimensions, active only, period match
with a 10-day tolerance and the FY / Q duration windows; basis-filing policies fall back to
latest filed; conflict when the chosen tag and accession carry different values; warnings
``CONCEPT_VARIANT_USED`` and ``RECAST_VALUES``), so engine tests exercise the real contract
without the ``cii.xbrl`` implementation. The builders return valid contract objects.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import yaml

from cii.contracts.enums import (
    ArchiveCikStatus,
    ErrorCode,
    FactSelectionPolicy,
    FactSourceKind,
    FactStatus,
    FilingIssuerEvidence,
    LastSuccessfulStage,
    PeriodBasis,
    PeriodType,
    SecPresence,
    StageStatus,
    WarningCode,
)
from cii.contracts.errors import CIIError, StorageError
from cii.contracts.facts import (
    ConceptGroups,
    FactQuery,
    FactSelection,
    FactSelectionRequest,
    FinancialFact,
    ResolvedPeriod,
)
from cii.contracts.filing import (
    Filing,
    FilingIssuerLink,
    FilingQuery,
    ProcessingVersions,
    StageStatusSet,
    archive_directory_url,
    form_family_of,
    is_amendment_form,
)
from cii.contracts.ids import dims_hash, fact_id_for, filing_id_for, issuer_id_for
from cii.contracts.sec_payloads import HeaderFiler
from cii.contracts.warning_texts import warning

REPO_ROOT = Path(__file__).resolve().parents[2]
CONCEPT_GROUPS_PATH = REPO_ROOT / "config" / "concept_groups.v1.0.yaml"
EMPTY_DIMS = dims_hash()
SNAPSHOT_ARTIFACT = UUID(int=0xA11CE)
TOLERANCE_DAYS = 10
WINDOWS = {PeriodBasis.FY: (335, 395), PeriodBasis.Q: (61, 121)}


def load_concept_groups() -> ConceptGroups:
    with CONCEPT_GROUPS_PATH.open(encoding="utf-8") as handle:
        return ConceptGroups.model_validate(yaml.safe_load(handle))


# --- builders -----------------------------------------------------------------------------------


def make_fact(
    *,
    cik: str,
    tag: str,
    value: Decimal | int | str,
    end: date,
    accession: str,
    start: date | None = None,
    form: str = "10-K",
    filed: date,
    fy: int | None = None,
    fp: str | None = None,
    unit: str = "USD",
    taxonomy: str = "us-gaap",
    status: FactStatus = FactStatus.active,
    dimensions: dict[str, str] | None = None,
) -> FinancialFact:
    dims = dict(dimensions or {})
    hashed = dims_hash(dims)
    return FinancialFact(
        fact_id=fact_id_for(cik, taxonomy, tag, unit, start, end, accession, hashed),
        issuer_id=issuer_id_for(cik),
        cik=cik,
        taxonomy=taxonomy,
        tag=tag,
        is_custom_taxonomy=False,
        unit=unit,
        value_numeric=Decimal(value),
        decimals=None,
        period_type=PeriodType.instant if start is None else PeriodType.duration,
        period_start=start,
        period_end=end,
        duration_days=None if start is None else (end - start).days + 1,
        reported_fiscal_year=fy,
        reported_fiscal_period=fp,
        form=form,
        filed_date=filed,
        accession_number=accession,
        filing_id=filing_id_for(accession),
        frame=None,
        dimensions=dims,
        dims_hash=hashed,
        source_kind=FactSourceKind.companyfacts,
        source_artifact_id=SNAPSHOT_ARTIFACT,
        extraction_version="companyfacts@1.0.0",
        status=status,
    )


def make_filing(
    *,
    cik: str,
    accession: str,
    form: str,
    filed: date,
    report: date | None,
    verified: bool = True,
    name: str = "Synthetic Chemical Co",
    co_registrant: tuple[str, str] | None = None,
) -> Filing:
    """A registered filing; ``verified`` sets the archive CIK and the SEC Archive URLs."""
    directory = archive_directory_url(cik, accession) if verified else None
    links = [
        FilingIssuerLink(
            issuer_id=issuer_id_for(cik),
            cik=cik,
            evidence=FilingIssuerEvidence.submissions,
            header_filer_ordinal=1,
        )
    ]
    filers = [
        HeaderFiler(
            ordinal=1,
            cik=cik,
            conformed_name=name,
            sic="2821",
            state_of_incorporation="DE",
            fiscal_year_end_mmdd="1231",
            form_type=form,
            file_number=None,
            film_number=None,
        )
    ]
    if co_registrant is not None:
        co_cik, co_name = co_registrant
        links.append(
            FilingIssuerLink(
                issuer_id=issuer_id_for(co_cik),
                cik=co_cik,
                evidence=FilingIssuerEvidence.header,
                header_filer_ordinal=2,
            )
        )
        filers.append(
            HeaderFiler(
                ordinal=2,
                cik=co_cik,
                conformed_name=co_name,
                sic="2821",
                state_of_incorporation="DE",
                fiscal_year_end_mmdd="1231",
                form_type=form,
                file_number=None,
                film_number=None,
            )
        )
    return Filing(
        filing_id=filing_id_for(accession),
        accession_number=accession,
        form=form,
        form_family=form_family_of(form),
        is_amendment=is_amendment_form(form),
        filing_date=filed,
        report_date=report,
        items=[],
        primary_document="doc-20251231.htm",
        primary_doc_description=form,
        is_xbrl=True,
        is_inline_xbrl=True,
        submitter_cik=accession[:10],
        submitter_is_filer=True,
        archive_cik=cik if verified else None,
        archive_cik_status=ArchiveCikStatus.verified if verified else ArchiveCikStatus.unresolved,
        linked_issuers=links,
        header_filers=filers if verified else [],
        sec_filing_index_url=f"{directory}{accession}-index.html" if directory else None,
        sec_primary_document_url=f"{directory}doc-20251231.htm" if directory else None,
        sec_filing_directory_url=directory,
        sec_presence=SecPresence.listed,
        amends_filing_id=None,
        stage_status=StageStatusSet(
            fetch=StageStatus.succeeded,
            parse=StageStatus.succeeded,
            validate=StageStatus.succeeded,
            index=StageStatus.not_requested,
        ),
        last_successful_stage=LastSuccessfulStage.validate,
        last_error_code=None,
        processing_versions=ProcessingVersions(),
    )


# --- FactService ----------------------------------------------------------------------------


class FakeFactService:
    """``FactService.query`` and ``concept_groups`` over an in-memory list of facts."""

    def __init__(self, facts: Iterable[FinancialFact] = (), groups: ConceptGroups | None = None):
        self.facts: list[FinancialFact] = list(facts)
        self.groups = groups or load_concept_groups()
        self.queries: list[FactQuery] = []

    def add(self, *facts: FinancialFact) -> None:
        self.facts.extend(facts)

    def query(self, q: FactQuery) -> list[FinancialFact]:
        self.queries.append(q)
        found = []
        for fact in self.facts:
            if fact.issuer_id != q.issuer_id:
                continue
            if q.taxonomy is not None and fact.taxonomy != q.taxonomy:
                continue
            if q.tags and fact.tag not in q.tags:
                continue
            if q.unit is not None and fact.unit != q.unit:
                continue
            if q.period_type is not None and fact.period_type is not q.period_type:
                continue
            if q.period_end_from is not None and fact.period_end < q.period_end_from:
                continue
            if q.period_end_to is not None and fact.period_end > q.period_end_to:
                continue
            if q.accession_number is not None and fact.accession_number != q.accession_number:
                continue
            if q.status is not None and fact.status is not q.status:
                continue
            found.append(fact)
        return sorted(found, key=lambda f: (f.tag, f.period_end, f.accession_number, f.unit))

    def concept_groups(self) -> ConceptGroups:
        return self.groups

    def load_companyfacts(self, *_args: object, **_kwargs: object) -> object:
        raise NotImplementedError("not used by cii.finance")

    def coverage(self, *_args: object, **_kwargs: object) -> object:
        raise NotImplementedError("not used by cii.finance")


# --- FactSelector (H §10.6) -------------------------------------------------------------------


def period_matches(fact: FinancialFact, period: ResolvedPeriod) -> bool:
    if abs((fact.period_end - period.period_end).days) > TOLERANCE_DAYS:
        return False
    if fact.period_type is PeriodType.instant:
        return period.period_start is None
    window = WINDOWS.get(period.basis)
    if window is None or fact.duration_days is None:
        return False
    if not window[0] <= fact.duration_days <= window[1]:
        return False
    if period.period_start is not None and fact.period_start is not None:
        return abs((fact.period_start - period.period_start).days) <= TOLERANCE_DAYS
    return True


class FakeFactSelector:
    """``FactSelector`` implementing the H §10.6 pseudocode."""

    def __init__(self, facts: FakeFactService) -> None:
        self._facts = facts
        self.requests: list[FactSelectionRequest] = []

    def select(self, req: FactSelectionRequest) -> FactSelection:
        self.requests.append(req)
        groups = self._facts.concept_groups()
        group = groups.groups[req.concept_group]
        tags = [*group.precedence, *group.variants]
        rank = {tag: index for index, tag in enumerate(tags)}
        cands = [
            f
            for f in self._facts.query(
                FactQuery(
                    issuer_id=req.issuer_id,
                    taxonomy=groups.default_taxonomy,
                    tags=tags,
                    unit=group.unit,
                    period_type=group.period_type,
                    status=FactStatus.active,
                )
            )
            if f.dims_hash == EMPTY_DIMS and period_matches(f, req.period)
        ]
        cands.sort(key=lambda f: (rank[f.tag], -f.filed_date.toordinal(), f.accession_number))
        if not cands:
            return FactSelection(selected=None, candidates=[], reason="missing", warnings=[])
        basis_policies = (
            FactSelectionPolicy.latest_annual_report_basis,
            FactSelectionPolicy.latest_quarterly_report_basis,
        )
        if req.policy in basis_policies:
            basis = [f for f in cands if f.accession_number == req.basis_accession]
            pool, reason = (basis, "basis_filing") if basis else (cands, "latest_filed")
        elif req.policy is FactSelectionPolicy.latest_filed:
            pool, reason = cands, "latest_filed"
        else:
            pool, reason = cands, "earliest_filed"
        sign = 1 if reason == "earliest_filed" else -1
        pool = sorted(
            pool, key=lambda f: (rank[f.tag], sign * f.filed_date.toordinal(), f.accession_number)
        )
        chosen = pool[0]
        conflicting = [
            f
            for f in pool
            if f.tag == chosen.tag
            and f.accession_number == chosen.accession_number
            and f.period_end == chosen.period_end
            and f.value_numeric != chosen.value_numeric
        ]
        if conflicting:
            return FactSelection(
                selected=None, candidates=cands[:10], reason="conflict", warnings=[]
            )
        warnings = []
        if chosen.tag in group.variants:
            warnings.append(warning(WarningCode.CONCEPT_VARIANT_USED, tag=chosen.tag))
        if any(
            f.tag == chosen.tag
            and f.accession_number != chosen.accession_number
            and f.period_start == chosen.period_start
            and f.period_end == chosen.period_end
            and f.value_numeric != chosen.value_numeric
            for f in cands
        ):
            warnings.append(warning(WarningCode.RECAST_VALUES, policy=req.policy.value))
        return FactSelection(
            selected=chosen, candidates=cands[:10], reason=reason, warnings=warnings
        )


# --- FilingRegistry -----------------------------------------------------------------------------


class FakeFilingRegistry:
    """``FilingRegistry.list_filings`` / ``get_filing`` over an in-memory list of filings."""

    def __init__(self, filings: Iterable[Filing] = ()) -> None:
        self.filings: list[Filing] = list(filings)
        self.get_calls = 0
        self.fail_with: CIIError | None = None
        self.hidden: set[str] = set()  # listed by list_filings, unknown to get_filing

    def add(self, *filings: Filing) -> None:
        self.filings.extend(filings)

    def list_filings(self, q: FilingQuery) -> list[Filing]:
        found = []
        for filing in self.filings:
            linked = {link.issuer_id for link in filing.linked_issuers}
            if q.issuer_ids and not linked & set(q.issuer_ids):
                continue
            if q.form_families is not None and filing.form_family not in q.form_families:
                continue
            if q.filing_date_from is not None and filing.filing_date < q.filing_date_from:
                continue
            if q.filing_date_to is not None and filing.filing_date > q.filing_date_to:
                continue
            report = filing.report_date
            if q.report_period_from is not None and (
                report is None or report < q.report_period_from
            ):
                continue
            if q.report_period_to is not None and (report is None or report > q.report_period_to):
                continue
            found.append(filing)
        found.sort(key=lambda f: (f.filing_date, f.accession_number), reverse=True)
        return found[: q.limit] if q.limit is not None else found

    def get_filing(self, ref: UUID | str) -> Filing:
        self.get_calls += 1
        if self.fail_with is not None:
            raise self.fail_with
        for filing in self.filings:
            known = ref in (filing.filing_id, filing.accession_number)
            if known and filing.accession_number not in self.hidden:
                return filing
        raise StorageError(
            ErrorCode.STORE_NOT_FOUND, retryable=False, user_message="Filing not found."
        )


def accessions(items: Sequence[FinancialFact]) -> list[str]:
    return sorted({item.accession_number for item in items})


__all__ = [
    "FakeFactSelector",
    "FakeFactService",
    "FakeFilingRegistry",
    "accessions",
    "load_concept_groups",
    "make_fact",
    "make_filing",
    "period_matches",
]
