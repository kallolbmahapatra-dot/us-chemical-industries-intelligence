"""``CatalogueQuery``: the catalogue read side (F §2.1, §4.2; J §3; ADR-0017 D-04).

Guarantees:

* entries are rows of ``v_catalogue`` plus flags computed from configuration (glossary §7):
  research-eligible = ``classification in {core, adjacent}`` and ``sec_reporting_status = active``;
  ``selectable`` = research-eligible and ``published_tier in {A, B}``; ``chat_enabled`` =
  selectable and ``research_readiness = indexed`` (research-ready); ``calc_enabled`` = selectable
  and at least one active fact; ``is_stale`` = no successful run or the last one older than
  ``staleness.stale_after_hours`` (48 h);
* ``search`` applies the J §3.1 filters (excluded and review-required issuers only when their
  classification is requested), sorts by name then CIK (stable) and paginates;
* ``resolve_mentions`` is deterministic alias matching (CIK, ticker, current and former names)
  within a scope, or, without one, over every catalogued issuer, where an issuer that no longer
  reports to the SEC gives way to a reporting issuer matched by the same words; it never calls a
  model; an ambiguous span yields one mention per issuer;
* ``research_ready_scope`` implements ADR-0017 D-04: user-selected research-ready issuers first
  in the user's order, then the remaining research-ready issuers by most recent qualifying filing
  date (``latest_tracked_filing_date``: the latest 10-K, 10-Q or selected 8-K in the availability
  window), ties by CIK ascending; at most ``min(limit, 12)``;
* a company occupies one research-scope position: research-ready issuers that are one company
  (``cii.catalogue.companies``: co-registrants of one 10-K, an approved relationship, a confirmed
  same-company record) are grouped before the limit is applied. A visitor-selected issuer stands for
  its company; otherwise the company's representative (the first filer of its combined report, or
  the parent) takes the place of its first-ordered member. Filings and citations stay with their
  own issuer.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID

from cii.catalogue.availability import filing_ref
from cii.catalogue.companies import (
    ApprovedRelationship,
    FilerOfFiling,
    approved_links,
    co_registrant_links,
    confirmed_record_links,
    group_companies,
    load_approved_relationships,
)
from cii.catalogue.models import CatalogueRow
from cii.catalogue.normalize import core_name_tokens, normalized_name, text_tokens
from cii.catalogue.readmodel import CatalogueReadModel
from cii.catalogue.repo import CatalogueRepository
from cii.contracts.app_views import (
    AvailabilitySummary,
    CatalogueSearch,
    EligibilitySummary,
    IssuerProfile,
    Page,
)
from cii.contracts.enums import (
    ErrorCode,
    FormFamily,
    IndustryClassification,
    PublishedTier,
    SecReportingStatus,
)
from cii.contracts.errors import CIIError, ToolInputError
from cii.contracts.filing import FilingQuery, FilingRef
from cii.contracts.ids import cik10
from cii.contracts.issuer import (
    CatalogueEntry,
    IssuerMention,
    IssuerRef,
    NameAlias,
    SicObservation,
    TickerObservation,
)
from cii.platform.clock import Clock, SystemClock
from cii.platform.request_cache import memo
from cii.registry.api import FilingRegistry

RESEARCH_READY_MAX = 12  # ADR-0017 D-04: the existing maximum of 12 research-ready issuers
_SELECTABLE_TIERS = (PublishedTier.A, PublishedTier.B)
_ELIGIBLE = (IndustryClassification.core, IndustryClassification.adjacent)
_CIK_MENTION = re.compile(r"(?i)\bCIK\s*[:#]?\s*0*([0-9]{1,10})\b|(?<![0-9])([0-9]{10})(?![0-9])")
_TICKER_TOKEN = re.compile(r"(?<![A-Za-z0-9.\-])(\$?)([A-Z][A-Z0-9.\-]{0,11})(?![A-Za-z0-9])")
_MIN_SINGLE_TOKEN_NAME = 3


def _invalid_issuer(ref: str) -> ToolInputError:
    return ToolInputError(
        ErrorCode.INPUT_INVALID_ISSUER,
        retryable=False,
        user_message="The issuer is not in the catalogue.",
        details={"issuer": ref[:64]},
    )


def is_research_eligible(row: CatalogueRow) -> bool:
    return row.classification in _ELIGIBLE and row.sec_reporting_status is SecReportingStatus.active


def entry_from_row(row: CatalogueRow, *, now: datetime, stale_after_hours: int) -> CatalogueEntry:
    selectable = is_research_eligible(row) and row.published_tier in _SELECTABLE_TIERS
    stale = row.last_success_at is None or now - row.last_success_at > timedelta(
        hours=stale_after_hours
    )
    status = row.last_attempt_status
    return CatalogueEntry(
        issuer=IssuerRef(issuer_id=row.issuer_id, cik=row.cik, name=row.current_name),
        tickers=list(row.tickers),
        exchanges=list(row.exchanges),
        classification=row.classification,
        business_category=row.business_category,
        us_domiciled=row.us_domiciled,
        incorporation_jurisdiction=row.incorporation_jurisdiction,
        incorporation_country=row.incorporation_country,
        sec_reporting_status=row.sec_reporting_status,
        exchange_listing_status=row.exchange_listing_status,
        published_tier=row.published_tier,
        data_tier=row.data_tier,
        latest_tracked_form=row.latest_tracked_form,
        latest_tracked_filing_date=row.latest_tracked_filing_date,
        tenk_count=row.tenk_count,
        tenk_amendment_count=row.tenk_amendment_count,
        tenq_count=row.tenq_count,
        tenq_amendment_count=row.tenq_amendment_count,
        eightk_selected_count=row.eightk_selected_count,
        tenk_filing_dates=list(row.tenk_filing_dates),
        tenq_filing_dates=list(row.tenq_filing_dates),
        eightk_filing_dates=list(row.eightk_filing_dates),
        xbrl_coverage_ratio=row.xbrl_coverage_ratio,
        core_concept_coverage=list(row.core_concept_coverage),
        last_success_at=row.last_success_at,
        last_attempt_status=status if status in ("succeeded", "failed") else None,
        is_stale=stale,
        research_readiness=row.research_readiness,
        selectable=selectable,
        chat_enabled=selectable and row.research_readiness == "indexed",
        calc_enabled=selectable and row.active_fact_count > 0,
        failure_reasons=list(row.failure_reasons),
    )


def is_research_ready(entry: CatalogueEntry) -> bool:
    """Glossary §7: selectable and at least one indexed filing."""
    return entry.selectable and entry.research_readiness == "indexed"


_NOT_REPORTING = frozenset(
    {SecReportingStatus.inactive, SecReportingStatus.deregistered, SecReportingStatus.never_periodic}
)


@dataclass(frozen=True)
class _NameKey:
    tokens: tuple[str, ...]
    issuer: IssuerRef
    current: bool = True  # the issuer's current name (False: a former name)


# Short names. Visitors name companies the way people do: "LyondellBasell", "DuPont", "Eastman",
# "Air Products" rather than "LyondellBasell Industries N.V." or "Air Products & Chemicals". A leading
# part of a *reporting* issuer's *current* core name is accepted as a mention of it when the visitor
# wrote every word of it capitalized, it is distinctive, and no reporting issuer's exact name occupies
# the same words. Distinctive: several words, or one word of at least _MIN_SHORT_NAME letters (any
# length >= 4 when written with an inner capital, "DuPont") that is not a generic company word or a
# common English word or place name. Former names are matched in full only: a former "China Green
# Agriculture" must not make "China" a company. When two reporting issuers share the short name, both
# are mentioned and the span is ambiguous (the scope policy then asks which one is meant); nothing is
# guessed. Live acceptance 2026-12-02: "Evaluate LyondellBasell's financial health" matched nothing and
# was answered about twelve other companies; "Compare Dow and Eastman" covered Dow alone.
_MIN_SHORT_NAME = 5
_MIN_CAMEL_SHORT_NAME = 4
_GENERIC_SHORT_NAME_WORDS = frozenset(
    {
        # common words and places that begin catalogued issuers' names (production catalogue,
        # 2026-12-02); in a question they are almost always the word, not the company
        "ALLIANCE", "ALPHA", "ASCENT", "ASPEN", "BLUE", "BRILLIANT", "CARING", "CHINA", "CHURCH",
        "COMPASS", "CUSTOM", "DISCOVERY", "FLEXIBLE", "FOCUS", "GATEWAY", "GULF", "HUDSON",
        "INNOVATIVE", "INSTINCT", "INTELLIGENT", "ISRAEL", "KARAT", "LATIN", "LEVEL", "LONGEVITY",
        "ODDITY", "PATRIOT", "PERIMETER", "PLATFORM", "QUANTUM", "RELATIVITY", "RELIANT",
        "SCIENTIST", "SOLSTICE", "STANDARD", "TETRA", "UNION", "UNIVERSAL", "VERDE", "SUMMIT",
        "PREMIER", "SUPERIOR", "PIONEER", "ATLAS", "OMEGA", "APEX", "LITHIUM", "SILICON",
        "TITANIUM", "CRYSTAL", "LIBERTY", "FREEDOM", "VISION", "VECTOR", "NOVA", "STELLAR",
        "EUROPE", "EUROPEAN", "ASIA", "ASIAN", "JAPAN", "CANADA", "CANADIAN", "MEXICO", "TEXAS",
        "LOUISIANA", "CALIFORNIA", "FLORIDA", "GEORGIA", "CAROLINA", "OHIO", "DELAWARE", "JERSEY",
        "AFRICA", "INDIA", "BRAZIL", "GERMANY", "BRITISH", "ENGLISH", "PACIFIC", "ATLANTIC",
        "FUTURE", "HEALTH", "NATURAL", "NATURE", "SMART", "SOLAR", "OCEAN", "RIVER", "VALLEY",
        "MOUNTAIN", "COAST", "COASTAL", "ISLAND", "STATE", "CAPITOL", "CITY", "METRO", "URBAN",
        "PRIME", "ELITE", "ROYAL", "CROWN", "EAGLE", "FALCON", "PHOENIX", "TRINITY", "UNITY",
        "HARMONY", "ESSENTIAL", "VITAL", "GOLDEN", "SILVER", "DIAMOND", "EMERALD", "SAPPHIRE",
        "PLANET", "EARTH", "GLOBE", "MATRIX", "NEXUS", "CATALYST", "FUSION", "SYNERGY", "THIRD",
        "SECOND", "SALT", "THORIUM", "OZONE", "SUNRISE", "SUNSET",
        "THE", "AND", "OF", "A", "AN", "FOR", "IN", "ON", "AT", "TO", "BY",
        "AMERICAN", "AMERICA", "NATIONAL", "UNITED", "GLOBAL", "INTERNATIONAL", "GENERAL", "FIRST",
        "NEW", "WORLD", "WORLDWIDE", "NORTH", "SOUTH", "EAST", "WEST", "WESTERN", "EASTERN",
        "NORTHERN", "SOUTHERN", "CENTRAL", "US", "USA", "ADVANCED", "APPLIED",
        "CHEMICAL", "CHEMICALS", "CHEMISTRY", "MATERIALS", "MATERIAL", "PRODUCTS", "PRODUCT",
        "INDUSTRIES", "INDUSTRIAL", "HOLDINGS", "HOLDING", "GROUP", "TECHNOLOGIES", "TECHNOLOGY",
        "SOLUTIONS", "SYSTEMS", "RESOURCES", "ENERGY", "SPECIALTY", "PERFORMANCE", "MINERALS",
        "PARTNERS", "CAPITAL", "SCIENCES", "SCIENCE", "LABORATORIES", "LABS", "BIO", "GREEN", "CLEAN",
        "PURE", "ORIGIN", "ELEMENT", "ELEMENTS", "PLASTICS", "POLYMERS", "COATINGS", "GASES", "OIL",
        "GAS", "WATER", "AIR", "CARBON", "METALS", "MINING", "PHARMACEUTICALS", "THERAPEUTICS",
        "CORPORATE", "ENTERPRISES", "COMPANIES", "COMPANY", "BRANDS", "SERVICES", "INNOVATIONS",
    }
)

_STOP_NAME_WORDS = frozenset({"THE", "AND", "OF", "A", "AN", "FOR", "IN", "ON", "AT", "TO", "BY"})

# A possessive written after a name: "Eastman Chemical's", "LyondellBasell’s" (the normalized token
# keeps no apostrophe, so it reads CHEMICALS / LYONDELLBASELLS and missed the name).
_POSSESSIVE = re.compile(r"['’][sS]$")


def _short_name_keys(names: Sequence[_NameKey], reporting: set[UUID]) -> list[_NameKey]:
    """Leading parts of reporting issuers' core names that may name them on their own."""
    # Only a reporting issuer's own name blocks a short name: the former "Eastman Co" (core name
    # EASTMAN) must not hide "Eastman" as the short name of the reporting Eastman Chemical Co; on the
    # shared span the non-reporting namesake then gives way (``_prefer_reporting``).
    exact = {key.tokens for key in names if key.issuer.issuer_id in reporting}
    keys: list[_NameKey] = []
    seen: set[tuple[tuple[str, ...], UUID]] = set()
    for key in names:
        if key.issuer.issuer_id not in reporting or not key.current:
            continue
        for size in range(1, len(key.tokens)):
            prefix = key.tokens[:size]
            if prefix in exact or (prefix, key.issuer.issuer_id) in seen:
                continue
            if size == 1:
                # one word: distinctive on its own ("LyondellBasell", "DuPont", "Eastman"); its
                # length is checked when matching, where the written form shows an inner capital
                if prefix[0] in _GENERIC_SHORT_NAME_WORDS or len(prefix[0]) < _MIN_CAMEL_SHORT_NAME:
                    continue
            elif prefix[0] in _STOP_NAME_WORDS or all(
                t in _STOP_NAME_WORDS or len(t) < 3 or t.isdigit() for t in prefix
            ):
                # several words ("Air Products"): each must be written capitalized (checked when
                # matching), so ordinary words in a sentence are not read as a company
                continue
            seen.add((prefix, key.issuer.issuer_id))
            keys.append(_NameKey(tokens=prefix, issuer=key.issuer))
    return keys


class RepositoryCatalogueQuery:
    """``CatalogueQuery`` over a ``CatalogueReadModel`` and the catalogue repository."""

    def __init__(
        self,
        *,
        read_model: CatalogueReadModel,
        repo: CatalogueRepository,
        filings: FilingRegistry | None = None,
        clock: Clock | None = None,
        stale_after_hours: int = 48,
        approved_relationships: Sequence[ApprovedRelationship] | None = None,
    ) -> None:
        self._read = read_model
        self._repo = repo
        self._filings = filings
        self._clock = clock or SystemClock()
        self._stale_hours = stale_after_hours
        # config/issuer_relationships.v1.csv unless a caller passes its own list
        self._approved = (
            tuple(approved_relationships)
            if approved_relationships is not None
            else load_approved_relationships()
        )

    # --- entries --------------------------------------------------------------------------

    def _entries(self) -> list[CatalogueEntry]:
        now = self._clock.now()
        return [
            entry_from_row(row, now=now, stale_after_hours=self._stale_hours)
            for row in self._read.rows()
        ]

    def _resolve_id(self, ref: UUID | str) -> UUID:
        if isinstance(ref, UUID):
            return ref
        cik: str | None = None
        try:
            cik = cik10(ref)
        except ValueError:
            cik = None
        issuer = self._repo.find_issuer_by_cik(cik) if cik is not None else None
        if issuer is None:
            raise _invalid_issuer(str(ref))
        return issuer.issuer_id

    def get_entry(self, ref: UUID | str) -> CatalogueEntry:
        return memo(("entry", str(ref)), lambda: self._get_entry(ref))

    def _get_entry(self, ref: UUID | str) -> CatalogueEntry:
        issuer_id = self._resolve_id(ref)
        row = self._read.row(issuer_id)
        if row is None:
            raise _invalid_issuer(str(ref))
        return entry_from_row(row, now=self._clock.now(), stale_after_hours=self._stale_hours)

    # --- search ---------------------------------------------------------------------------

    def search(self, q: CatalogueSearch) -> Page[CatalogueEntry]:
        matches = [e for e in self._entries() if self._passes(e, q)]
        if q.text:
            matches = [e for e in matches if self._text_matches(e, q.text)]
        matches.sort(key=lambda e: (e.issuer.name.casefold(), e.issuer.cik))
        start = (q.page - 1) * q.page_size
        return Page[CatalogueEntry](
            items=matches[start : start + q.page_size],
            total=len(matches),
            page=q.page,
            page_size=q.page_size,
        )

    @staticmethod
    def _passes(e: CatalogueEntry, q: CatalogueSearch) -> bool:
        if e.classification not in q.classifications:
            return False
        if q.business_categories and e.business_category not in q.business_categories:
            return False
        if not q.include_foreign_domiciled and e.us_domiciled is not True:
            return False
        if e.published_tier is None or e.published_tier not in q.tiers:
            return False
        if not q.include_inactive and e.sec_reporting_status is not SecReportingStatus.active:
            return False
        return not q.readiness or e.research_readiness in q.readiness

    def _text_matches(self, e: CatalogueEntry, raw: str) -> bool:
        text = raw.strip()
        if not text:
            return True
        if text.isdigit():
            try:
                return cik10(text) == e.issuer.cik
            except ValueError:
                return False
        upper = text.upper()
        if any(t == upper or t.startswith(upper) for t in e.tickers):
            return True
        needle = normalized_name(text)
        if not needle:
            return False
        names = [normalized_name(e.issuer.name)] + [
            a.normalized_name for a in self._repo.list_aliases(e.issuer.issuer_id)
        ]
        return any(needle in name for name in names)

    # --- profile --------------------------------------------------------------------------

    def get_profile(self, ref: UUID | str) -> IssuerProfile:
        entry = self.get_entry(ref)
        issuer_id = entry.issuer.issuer_id
        issuer = self._repo.get_issuer(issuer_id)
        if issuer is None:
            raise _invalid_issuer(str(ref))
        former = [
            NameAlias(
                alias_type="former_name",
                name=a.name,
                sec_valid_from=a.sec_valid_from,
                sec_valid_to=a.sec_valid_to,
                first_observed_at=a.first_observed_at,
                last_observed_at=a.last_observed_at,
            )
            for a in self._repo.list_aliases(issuer_id)
            if a.alias_type == "former_name"
        ]
        tickers = [
            TickerObservation(
                ticker=t.ticker,
                exchange=t.exchange,
                source=t.source,
                first_observed_at=t.first_observed_at,
                last_observed_at=t.last_observed_at,
                is_current=t.is_current,
            )
            for t in self._repo.list_ticker_observations(issuer_id)
        ]
        sics = [
            SicObservation(
                sic=s.sic,
                sic_description=s.sic_description,
                source=s.source,
                first_observed_at=s.first_observed_at,
                last_observed_at=s.last_observed_at,
                is_current=s.is_current,
            )
            for s in self._repo.list_sic_observations(issuer_id)
        ]
        decision = (
            self._repo.get_decision(issuer.current_decision_id)
            if issuer.current_decision_id
            else None
        )
        eligibility = (
            EligibilitySummary(
                classification=decision.classification,
                business_category=decision.business_category,
                decision_basis=decision.decision_basis,
                rules_version=decision.rules_version,
                rationale=decision.rationale,
                decided_by=decision.decided_by,
                decided_at=decision.decided_at,
                reason_codes=list(decision.reason_codes),
            )
            if decision is not None
            else None
        )
        run = self._repo.latest_successful_availability(
            issuer_id
        ) or self._repo.latest_availability(issuer_id)
        availability = None
        if run is not None:
            r = run.result
            cov = r.expected_coverage
            availability = AvailabilitySummary(
                check_time=r.check_time,
                window_start_date=r.window_start_date,
                window_end_date=r.window_end_date,
                expected_coverage_status=cov.status,
                expected_next_form=cov.next_expected_form,
                expected_period_end=cov.next_expected_period_end,
                statutory_due=cov.statutory_due_date,
                adjusted_due=cov.adjusted_due_date,
                operational_due=cov.operational_due_date,
                primary_download_status=r.primary_download_status,
                companyfacts_status=r.companyfacts_status,
                period_consistency_status=r.period_consistency_status,
                unit_consistency_status=r.unit_consistency_status,
            )
        indexed = self._indexed_filings(issuer_id)
        return IssuerProfile(
            entry=entry,
            former_names=former,
            ticker_observations=tickers,
            sic_observations=sics,
            filer_category=issuer.filer_category,
            fiscal_year_end_mmdd=issuer.fiscal_year_end_mmdd,
            business_address_country=issuer.business_address_country,
            eligibility=eligibility,
            availability=availability,
            indexed_filings=indexed,
            indexed_document_count=len(indexed),
        )

    def _issuer_ref(self, issuer_id: UUID) -> IssuerRef | None:
        rec = self._repo.get_issuer(issuer_id)
        return (
            IssuerRef(issuer_id=rec.issuer_id, cik=rec.cik, name=rec.current_name) if rec else None
        )

    def _indexed_filings(self, issuer_id: UUID) -> list[FilingRef]:
        if self._filings is None:
            return []
        filings = []
        try:
            filings = self._filings.list_filings(
                FilingQuery(issuer_ids=[issuer_id], only_indexed=True)
            )
        except CIIError:
            filings = []
        return [filing_ref(f, issuer_id, self._issuer_ref) for f in filings]

    # --- research-ready scope (ADR-0017 D-04) ---------------------------------------------

    def research_ready_scope(
        self, selected: Sequence[UUID], *, limit: int = RESEARCH_READY_MAX
    ) -> list[CatalogueEntry]:
        if limit < 1:
            raise ToolInputError(
                ErrorCode.TOOL_INPUT_INVALID,
                retryable=False,
                user_message="The issuer limit must be at least 1.",
            )
        entries = self._entries()
        companies = self._research_ready_companies([e for e in entries if is_research_ready(e)])
        return order_research_ready(entries, selected, limit, company_of=companies)

    def discovered_count(self) -> int:
        return len(self._repo.list_issuers())

    def research_ready_entries(self) -> list[CatalogueEntry]:
        return sorted((e for e in self._entries() if is_research_ready(e)), key=_recency)

    def research_ready_companies(self) -> dict[UUID, UUID]:
        return self._research_ready_companies([e for e in self._entries() if is_research_ready(e)])

    def _research_ready_companies(self, ready: Sequence[CatalogueEntry]) -> dict[UUID, UUID]:
        """Each research-ready issuer and the issuer that represents its company (one per request)."""
        return memo(("research_ready_companies",), lambda: self._companies(ready))

    def _companies(self, ready: Sequence[CatalogueEntry]) -> dict[UUID, UUID]:
        cik_of = {e.issuer.issuer_id: e.issuer.cik for e in ready}
        if len(cik_of) < 2:
            return {issuer_id: issuer_id for issuer_id in cik_of}
        links = [
            *co_registrant_links(self._annual_report_filers(list(cik_of)), cik_of),
            *approved_links(self._approved, {cik: issuer_id for issuer_id, cik in cik_of.items()}),
            *confirmed_record_links(self._repo.list_confirmed_relationships(), cik_of),
        ]
        company_of, _applied = group_companies(cik_of, links)
        return company_of

    def _annual_report_filers(self, issuer_ids: list[UUID]) -> list[FilerOfFiling[UUID]]:
        """Every catalogued filer of the issuers' 10-Ks (``filing_issuer``), for co-registrants."""
        if self._filings is None:
            return []
        filings = self._filings.list_filings(
            FilingQuery(issuer_ids=issuer_ids, form_families=[FormFamily.form_10k])
        )
        return [
            FilerOfFiling(
                accession_number=filing.accession_number,
                filing_date=filing.filing_date,
                issuer=link.issuer_id,
                header_filer_ordinal=link.header_filer_ordinal,
            )
            for filing in filings
            for link in filing.linked_issuers
        ]

    # --- mentions -------------------------------------------------------------------------

    def resolve_mentions(self, text: str, within: list[UUID]) -> list[IssuerMention]:
        scope = set(within)
        # Over the whole catalogue, names are matched against every catalogued issuer so that the
        # longest name the question actually uses wins ("Halden Gases" is not "Halden"). Issuers that
        # no longer report only lose to a reporting issuer matched by the very same words: a census
        # catalogue holds many deregistered namesakes ("Linde Inc" next to "Linde plc"), and a
        # question about such a shared name is about the company that files today. A name only a
        # non-reporting issuer carries stays a mention of it, so the question is clarified rather
        # than answered about other companies.
        issuers = [i for i in self._repo.list_issuers() if not scope or i.issuer_id in scope]
        reporting = {i.issuer_id for i in issuers if i.sec_reporting_status not in _NOT_REPORTING}
        refs = {
            i.issuer_id: IssuerRef(issuer_id=i.issuer_id, cik=i.cik, name=i.current_name)
            for i in issuers
        }
        found: list[tuple[int, int, IssuerRef, str]] = []

        by_cik = {i.cik: refs[i.issuer_id] for i in issuers}
        for match in _CIK_MENTION.finditer(text):
            digits = match.group(1) or match.group(2)
            ref = by_cik.get(digits.zfill(10))
            if ref is not None:
                found.append((match.start(), match.end(), ref, match.group(0)))

        tickers: dict[str, list[IssuerRef]] = {}
        names: list[_NameKey] = []
        for issuer in issuers:
            ref = refs[issuer.issuer_id]
            # Tickers and former names are read for scoped and reporting issuers. Outside a scope, an
            # issuer that no longer reports is matched by its current name and CIK only: a census
            # catalogue holds over a thousand of them, and each read is a database round trip.
            full = bool(scope) or issuer.issuer_id in reporting
            for obs in self._repo.list_ticker_observations(issuer.issuer_id) if full else []:
                if obs.is_current:
                    bucket = tickers.setdefault(obs.ticker, [])
                    if ref not in bucket:
                        bucket.append(ref)
            seen: set[tuple[str, ...]] = set()
            former = [a.name for a in self._repo.list_aliases(issuer.issuer_id)] if full else []
            for position, alias_name in enumerate([issuer.current_name, *former]):
                core = core_name_tokens(alias_name)
                if not core or core in seen:
                    continue
                if len(core) == 1 and len(core[0]) < _MIN_SINGLE_TOKEN_NAME:
                    continue
                seen.add(core)
                names.append(_NameKey(tokens=core, issuer=ref, current=position == 0))

        for match in _TICKER_TOKEN.finditer(text):
            dollar, symbol = match.group(1), match.group(2)
            if len(symbol) == 1 and not dollar:
                continue  # one-letter tickers only as "$X"
            for ref in tickers.get(symbol, []):
                found.append((match.start(), match.end(), ref, match.group(0)))

        words = text_tokens(text)
        # (token, alternative without a possessive "'s", end of the alternative)
        forms = [
            (token, token[:-1], end - 2) if _POSSESSIVE.search(text[begin:end]) else (token, None, end)
            for token, begin, end in words
        ]

        def matches(key: _NameKey, start_index: int) -> int | None:
            """End offset of ``key`` read at ``start_index`` (a possessive only on its last word)."""
            size = len(key.tokens)
            if start_index + size > len(words):
                return None
            for offset, wanted in enumerate(key.tokens):
                token, bare, bare_end = forms[start_index + offset]
                last = offset == size - 1
                if token == wanted:
                    if last:
                        return words[start_index + offset][2]
                    continue
                if last and bare is not None and bare == wanted:
                    return bare_end
                return None
            return None

        exact_spans: set[tuple[int, int]] = set()
        for start_index in range(len(words)):
            for key in names:
                end = matches(key, start_index)
                if end is not None:
                    begin = words[start_index][1]
                    found.append((begin, end, key.issuer, text[begin:end]))
                    if key.issuer.issuer_id in reporting or scope:
                        exact_spans.add((begin, end))
        if not scope:
            short_keys = _short_name_keys(names, reporting)
            for start_index in range(len(words)):
                begin = words[start_index][1]
                if not text[begin].isupper():
                    continue  # a short name is accepted only as written as a proper noun
                for key in short_keys:
                    end = matches(key, start_index)
                    if end is None or (begin, end) in exact_spans:
                        continue
                    span_words = words[start_index : start_index + len(key.tokens)]
                    if not all(text[w_begin].isupper() for _t, w_begin, _e in span_words):
                        continue
                    if len(key.tokens) == 1:
                        written = text[begin:end]
                        camel = any(ch.isupper() for ch in written[1:]) and not written.isupper()
                        if len(key.tokens[0]) < (_MIN_CAMEL_SHORT_NAME if camel else _MIN_SHORT_NAME):
                            continue
                    found.append((begin, end, key.issuer, text[begin:end]))

        mentions = _select_spans(found)
        if scope:
            return mentions
        reporting_names = {key.tokens for key in names if key.issuer.issuer_id in reporting}
        return _prefer_reporting(mentions, reporting, reporting_names)


def _select_spans(found: list[tuple[int, int, IssuerRef, str]]) -> list[IssuerMention]:
    """Longest spans win over spans they overlap; equal spans keep every issuer (ambiguity)."""
    spans = sorted({(s, e) for s, e, _r, _t in found}, key=lambda se: (-(se[1] - se[0]), se[0]))
    chosen: list[tuple[int, int]] = []
    for start, end in spans:
        if all(end <= cs or start >= ce for cs, ce in chosen):
            chosen.append((start, end))
    chosen_set = set(chosen)
    mentions: dict[tuple[int, int, UUID], IssuerMention] = {}
    for start, end, ref, matched in found:
        key = (start, end, ref.issuer_id)
        if (start, end) in chosen_set and key not in mentions:
            mentions[key] = IssuerMention(
                issuer=ref, matched_text=matched, char_start=start, char_end=end
            )
    return sorted(mentions.values(), key=lambda m: (m.char_start, m.char_end, m.issuer.cik))


def _prefer_reporting(
    mentions: list[IssuerMention], reporting: set[UUID], reporting_names: set[tuple[str, ...]]
) -> list[IssuerMention]:
    """Keep a mention of an issuer that no longer reports only when nothing live can be meant.

    It is dropped when a reporting issuer shares its span, and when the matched words begin the
    name of a reporting issuer: "Eastman" is the whole name of the former "Eastman Co" but more
    likely short for "Eastman Chemical". A CIK names one issuer and is always kept.
    """
    live_spans = {(m.char_start, m.char_end) for m in mentions if m.issuer.issuer_id in reporting}

    def abbreviates_a_live_name(m: IssuerMention) -> bool:
        words = tuple(token for token, _start, _end in text_tokens(m.matched_text))
        return any(len(name) > len(words) and name[: len(words)] == words for name in reporting_names)

    return [
        m
        for m in mentions
        if m.issuer.issuer_id in reporting
        or ((m.char_start, m.char_end) not in live_spans and not abbreviates_a_live_name(m))
    ]


def order_research_ready(
    entries: Sequence[CatalogueEntry],
    selected: Sequence[UUID],
    limit: int,
    *,
    company_of: Mapping[UUID, UUID] | None = None,
) -> list[CatalogueEntry]:
    """ADR-0017 D-04 ordering over research-ready entries, one position per company (pure).

    ``company_of`` maps an issuer to the issuer that represents its company
    (``cii.catalogue.companies``); an issuer it does not name is a company of its own. The first
    selected member of a company stands for it. Among the rest, a company takes the place of its
    first member in D-04 order and is represented by its representative when that one is
    research-ready. The limit is applied after grouping, so a company never uses two positions.
    """
    cap = max(0, min(limit, RESEARCH_READY_MAX))
    ready = {e.issuer.issuer_id: e for e in entries if is_research_ready(e)}
    groups = company_of or {}

    def company(issuer_id: UUID) -> UUID:
        return groups.get(issuer_id, issuer_id)

    ordered: list[CatalogueEntry] = []
    taken: set[UUID] = set()
    for issuer_id in selected:
        entry = ready.get(issuer_id)
        if entry is not None and company(issuer_id) not in taken:
            ordered.append(entry)
            taken.add(company(issuer_id))
    for entry in sorted(ready.values(), key=_recency):
        key = company(entry.issuer.issuer_id)
        if key not in taken:
            ordered.append(ready.get(key, entry))
            taken.add(key)
    return ordered[:cap]


def _recency(e: CatalogueEntry) -> tuple[int, int, str]:
    """D-04 rules 2 and 3: most recent qualifying filing first, undated last, CIK ascending."""
    filed: date | None = e.latest_tracked_filing_date
    return (0 if filed else 1, -(filed.toordinal() if filed else 0), e.issuer.cik)


__all__ = [
    "RESEARCH_READY_MAX",
    "RepositoryCatalogueQuery",
    "entry_from_row",
    "is_research_eligible",
    "is_research_ready",
    "order_research_ready",
]
