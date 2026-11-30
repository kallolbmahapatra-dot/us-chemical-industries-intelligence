"""Catalogue read model: rows of ``v_catalogue`` (E §3.12).

``CatalogueReadModel`` has two implementations with the same semantics:

* ``PostgresCatalogueReadModel`` (``pg_repo.py``) selects from the views ``v_catalogue`` and
  ``v_issuer_availability_current``;
* ``InMemoryCatalogueReadModel`` (here) computes the same columns from the in-memory catalogue
  repository, the filing registry (indexed filings) and the fact service (active facts), following
  the view definitions: availability columns from the latest *successful* run, the latest attempt
  of any status, failure reasons ``COALESCE(ok.failure_reasons, last_attempt.failure_reasons)``,
  tickers of current ``submissions_api`` / ``bulk_submissions_zip`` observations, and
  ``research_readiness`` = indexed | facts_only | metadata_only.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable
from uuid import UUID

from cii.catalogue.models import CatalogueRow, IssuerRecord, research_readiness_of
from cii.catalogue.repo import CatalogueRepository
from cii.contracts.errors import CIIError
from cii.contracts.facts import FactQuery
from cii.contracts.filing import FilingQuery
from cii.registry.api import FilingRegistry
from cii.xbrl.api import FactService

_CATALOGUE_TICKER_SOURCES = frozenset({"submissions_api", "bulk_submissions_zip"})


@runtime_checkable
class CatalogueReadModel(Protocol):
    def rows(self) -> list[CatalogueRow]: ...

    def row(self, issuer_id: UUID) -> CatalogueRow | None: ...


class InMemoryCatalogueReadModel:
    def __init__(
        self,
        repo: CatalogueRepository,
        *,
        filings: FilingRegistry | None = None,
        facts: FactService | None = None,
    ) -> None:
        self._repo = repo
        self._filings = filings
        self._facts = facts

    def rows(self) -> list[CatalogueRow]:
        return [self._row(issuer) for issuer in self._repo.list_issuers()]

    def row(self, issuer_id: UUID) -> CatalogueRow | None:
        issuer = self._repo.get_issuer(issuer_id)
        return self._row(issuer) if issuer is not None else None

    def _indexed_count(self, issuer_id: UUID) -> int:
        if self._filings is None:
            return 0
        count = 0
        try:
            count = len(
                {
                    f.filing_id
                    for f in self._filings.list_filings(
                        FilingQuery(issuer_ids=[issuer_id], only_indexed=True)
                    )
                }
            )
        except CIIError:
            count = 0
        return count

    def _fact_count(self, issuer_id: UUID) -> int:
        if self._facts is None:
            return 0
        return len(self._facts.query(FactQuery(issuer_id=issuer_id)))

    def _row(self, issuer: IssuerRecord) -> CatalogueRow:
        tickers = [
            o
            for o in self._repo.list_ticker_observations(issuer.issuer_id)
            if o.is_current and o.source in _CATALOGUE_TICKER_SOURCES
        ]
        attempt = self._repo.latest_availability(issuer.issuer_id)
        ok = self._repo.latest_successful_availability(issuer.issuer_id)
        r = ok.result if ok is not None else None
        indexed = self._indexed_count(issuer.issuer_id)
        facts = self._fact_count(issuer.issuer_id)
        if r is not None:
            reasons = tuple(r.failure_reasons)
        elif attempt is not None:
            reasons = tuple(attempt.result.failure_reasons)
        else:
            reasons = ()
        return CatalogueRow(
            issuer_id=issuer.issuer_id,
            cik=issuer.cik,
            current_name=issuer.current_name,
            classification=issuer.classification,
            business_category=issuer.business_category,
            us_domiciled=issuer.us_domiciled,
            incorporation_jurisdiction=issuer.incorporation_jurisdiction,
            incorporation_country=issuer.incorporation_country,
            business_address_country=issuer.business_address_country,
            sec_reporting_status=issuer.sec_reporting_status,
            exchange_listing_status=issuer.exchange_listing_status,
            filer_category=issuer.filer_category,
            fiscal_year_end_mmdd=issuer.fiscal_year_end_mmdd,
            tickers=tuple(sorted({o.ticker for o in tickers})),
            exchanges=tuple(sorted({o.exchange for o in tickers if o.exchange is not None})),
            published_tier=r.published_tier if r else None,
            data_tier=r.data_tier if r else None,
            last_success_at=r.check_time if r else None,
            last_attempt_at=attempt.result.check_time if attempt else None,
            last_attempt_status=attempt.result.run_status if attempt else None,
            latest_tracked_form=r.latest_tracked.form if r and r.latest_tracked else None,
            latest_tracked_filing_date=(
                r.latest_tracked.filing_date if r and r.latest_tracked else None
            ),
            tenk_count=r.tenk_count if r else 0,
            tenk_amendment_count=r.tenk_amendment_count if r else 0,
            tenq_count=r.tenq_count if r else 0,
            tenq_amendment_count=r.tenq_amendment_count if r else 0,
            eightk_selected_count=r.eightk_selected_count if r else 0,
            tenk_filing_dates=tuple(r.tenk_filing_dates) if r else (),
            tenq_filing_dates=tuple(r.tenq_filing_dates) if r else (),
            eightk_filing_dates=tuple(r.eightk_filing_dates) if r else (),
            xbrl_coverage_ratio=r.xbrl_coverage_ratio if r else None,
            companyfacts_status=r.companyfacts_status if r else None,
            core_concept_coverage=tuple(r.core_concept_coverage) if r else (),
            failure_reasons=reasons,
            indexed_filing_count=indexed,
            active_fact_count=facts,
            research_readiness=research_readiness_of(indexed, facts),
        )


__all__ = ["CatalogueReadModel", "InMemoryCatalogueReadModel"]
