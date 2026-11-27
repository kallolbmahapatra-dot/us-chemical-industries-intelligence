"""Issuer discovery and refresh (G §4.1-§4.6, §4.11; ADR-0006).

Guarantees:

* identity is the CIK (``cik10``) and ``issuer_id = issuer_id_for(cik)``; issuers are never merged
  or deleted (G §4.2, §4.10);
* names and former names become ``issuer_alias`` rows with the G §4.2 normalized name;
* tickers (per ``(ticker, exchange)`` pair) and SIC codes are observation intervals (G §4.3):
  an unchanged value refreshes ``last_observed_at``, a changed or vanished value closes the open
  interval and a new value opens one;
* SEC reporting status (G §4.4, 548 trailing dates in America/New_York), exchange listing status
  (G §4.5) and domicile (G §4.6, D-08; an unknown or empty incorporation code gives
  ``us_domiciled = None``, never ``False``) are recomputed on every refresh;
* the submissions snapshot is registered through ``ArtifactRegistry.register_original`` and the
  filings through ``FilingRegistry.upsert_filings_from_submissions`` (with ``history_since`` also
  the ``filings.files[]`` pages that reach that date);
* eligibility is re-evaluated after every refresh; every discovery run is recorded in
  ``discovery_run``.

``run_discovery`` supports two sources:

* ``submissions_api`` over an explicit candidate CIK list (a constructor argument, see the contract
  candidate in ``models.py``), every known issuer and every nominated issuer; non-known CIKs outside
  the predicate are counted per SIC and not stored;
* ``bulk_submissions_zip`` (ADR-0006 step 1; D-7): one ``SecClient.download_bulk_submissions``
  request streams the census ZIP to a private staging directory; ``cii.catalogue.bulk`` applies the
  G §3.6 ZIP controls and the G §4.1 predicate (SIC 2800-2899 minus the hard exclusions, the
  supplemental SICs, every known issuer, every nominated issuer). Each candidate's exact entry bytes
  are registered as a ``bulk_candidate_extract`` original (``register_original_bytes``; provenance =
  the ZIP's HTTP metadata, content type of the JSON member) before the identity, observation
  (``source = bulk_submissions_zip``) and eligibility steps shared with the API path. Known issuers
  without a main entry in a fully read archive become ``missing_from_latest_run`` (never deleted);
  a known issuer whose entry could not be read is counted as failed, not missing. The ZIP is never
  registered and is deleted when the run ends. ``discovery_run.source_metadata`` keeps the URL,
  HTTP metadata, size and SHA-256 of the ZIP; ``discovery_run.counts`` keeps the complete archive
  and record accounting with its reconciliation identities; the ``candidate_manifest`` lists every
  candidate with its entry SHA-256 and extract artifact id. ``run_bulk_census`` returns the same
  run with the in-memory census details used by the catalogue export (``census_export``).
"""

from __future__ import annotations

import hashlib
import json
import tempfile
from collections import Counter
from collections.abc import Callable, Container, Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from functools import partial
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from cii.catalogue.bulk import (
    ArchiveInspection,
    BulkCensusReader,
    BulkZipPolicy,
    CensusRecord,
    CensusTally,
    ParsedEntry,
    RecordStatus,
    SicBucket,
    reconciliation_checks,
    sic_bucket,
)
from cii.catalogue.eligibility import (
    RESEARCH_CLASSES,
    EligibilityInputs,
    RuleBasedEligibilityService,
    evaluate_rules,
)
from cii.catalogue.models import (
    AliasRecord,
    DiscoveryRunRecord,
    IssuerRecord,
    LocationCode,
    SicObservationRecord,
    SicPlan,
    TickerObservationRecord,
    TickerPlan,
)
from cii.catalogue.normalize import normalized_name
from cii.catalogue.repo import CatalogueRepository
from cii.catalogue.rules import AvailabilityRules, EligibilityRules
from cii.contracts.enums import (
    ArtifactType,
    DiscoveryPresence,
    DiscoverySourceKind,
    ErrorCode,
    ExchangeListingStatus,
    FormFamily,
    IndustryClassification,
    RunLifecycleStatus,
    SecReportingStatus,
)
from cii.contracts.errors import CIIError, SecError, ToolInputError
from cii.contracts.filing import (
    HttpProvenance,
    ProducerProvenance,
    form_family_of,
    is_amendment_form,
)
from cii.contracts.ids import cik10, issuer_id_for, sha256_hex
from cii.contracts.issuer import (
    DiscoveryRunSummary,
    DiscoverySource,
    EligibilityDecision,
    Issuer,
    IssuerSnapshot,
    NameAlias,
    SicObservation,
    TickerObservation,
)
from cii.contracts.sec_payloads import (
    SecDownload,
    SecJson,
    SubmissionsDoc,
    SubmissionsFilingRow,
    SubmissionsFilings,
    SubmissionsPage,
)
from cii.platform.clock import Clock, SystemClock
from cii.registry.api import ArtifactRegistry, FilingRegistry
from cii.sec.api import SecClient

SOURCE = "submissions_api"
BULK_SOURCE = "bulk_submissions_zip"
PERIODIC_FAMILIES = frozenset(
    {FormFamily.form_10k, FormFamily.form_10q, FormFamily.form_20f, FormFamily.form_40f}
)
_TICKER_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-")
_MANIFEST_PRODUCER = "cii.catalogue.discovery"
_MANIFEST_VERSION = "1.0.0"
_BULK_MANIFEST_PRODUCER = "cii.catalogue.discovery.bulk"
_BULK_MANIFEST_VERSION = "1.0.0"
# The extract is the JSON member of the ZIP: its media type, not the transport's (application/zip).
_EXTRACT_CONTENT_TYPE = "application/json"


# --- pure helpers ------------------------------------------------------------------------------


def plan_ticker_update(
    existing: Sequence[TickerObservationRecord],
    pairs: Sequence[tuple[str, str | None]],
    *,
    issuer_id: UUID,
    source: str,
    now_at: datetime,
    new_id: Callable[[], UUID],
) -> TickerPlan:
    """G §4.3 for a multi-valued source: compare per ``(ticker, exchange)`` pair."""
    open_obs = {(o.ticker, o.exchange): o for o in existing if o.is_current and o.source == source}
    observed: list[tuple[str, str | None]] = []
    for pair in pairs:
        if pair not in observed:
            observed.append(pair)
    touch = tuple(o.observation_id for key, o in open_obs.items() if key in observed)
    close = tuple(o.observation_id for key, o in open_obs.items() if key not in observed)
    insert = tuple(
        TickerObservationRecord(
            observation_id=new_id(),
            issuer_id=issuer_id,
            ticker=ticker,
            exchange=exchange,
            source=source,
            first_observed_at=now_at,
            last_observed_at=now_at,
            is_current=True,
        )
        for ticker, exchange in observed
        if (ticker, exchange) not in open_obs
    )
    return TickerPlan(touch=touch, close=close, insert=insert, observed_at=now_at)


def plan_sic_update(
    existing: Sequence[SicObservationRecord],
    sic: str | None,
    description: str | None,
    *,
    issuer_id: UUID,
    source: str,
    now_at: datetime,
    run_id: UUID | None,
    new_id: Callable[[], UUID],
) -> SicPlan:
    """G §4.3 for the single-valued SIC of a source; a missing SIC changes nothing."""
    open_obs = [o for o in existing if o.is_current and o.source == source]
    if sic is None:
        return SicPlan(touch=(), close=(), insert=(), observed_at=now_at, run_id=run_id)
    touch = tuple(o.observation_id for o in open_obs if o.sic == sic)
    close = tuple(o.observation_id for o in open_obs if o.sic != sic)
    insert: tuple[SicObservationRecord, ...] = ()
    if not touch:
        insert = (
            SicObservationRecord(
                observation_id=new_id(),
                issuer_id=issuer_id,
                sic=sic,
                sic_description=description,
                source=source,
                first_observed_at=now_at,
                last_observed_at=now_at,
                first_run_id=run_id,
                last_run_id=run_id,
                is_current=True,
            ),
        )
    return SicPlan(touch=touch, close=close, insert=insert, observed_at=now_at, run_id=run_id)


@dataclass(frozen=True)
class FilingFact:
    form: str
    filing_date: date


def reporting_status(
    filings: Iterable[FilingFact],
    today: date,
    *,
    active_within_dates: int,
    history_complete: bool,
) -> tuple[SecReportingStatus, date | None]:
    """G §4.4: deregistered | never_periodic | active | inactive (``unknown`` if undecidable)."""
    rows = list(filings)
    periodic = [
        r.filing_date
        for r in rows
        if form_family_of(r.form) in PERIODIC_FAMILIES and not is_amendment_form(r.form)
    ]
    latest = max(periodic) if periodic else None
    dereg = [r.filing_date for r in rows if form_family_of(r.form) is FormFamily.DEREG]
    if dereg and (latest is None or max(dereg) > latest):
        return SecReportingStatus.deregistered, latest
    if latest is None:
        status = (
            SecReportingStatus.never_periodic if history_complete else SecReportingStatus.unknown
        )
        return status, None
    threshold = date.fromordinal(today.toordinal() - (active_within_dates - 1))
    if latest >= threshold:
        return SecReportingStatus.active, latest
    return SecReportingStatus.inactive, latest


def listing_status(
    tickers: Sequence[str], exchanges: Sequence[str | None]
) -> ExchangeListingStatus:
    """G §4.5: listed if tickers and exchanges are non-empty, not_listed if both are empty."""
    has_tickers = any(t for t in tickers)
    has_exchanges = any(e for e in exchanges)
    if has_tickers and has_exchanges:
        return ExchangeListingStatus.listed
    if not has_tickers and not has_exchanges:
        return ExchangeListingStatus.not_listed
    return ExchangeListingStatus.unknown


@dataclass(frozen=True)
class Domicile:
    incorporation_code: str | None
    incorporation_jurisdiction: str | None
    incorporation_country: str | None
    us_domiciled: bool | None
    business_address_country: str | None


def resolve_domicile(doc: SubmissionsDoc, lookup: Callable[[str], LocationCode | None]) -> Domicile:
    """G §4.6 (D-08). Unknown codes are not stored (FK to the reference table) and give None."""
    code = (doc.stateOfIncorporation or "").strip().upper() or None
    ref = lookup(code) if code else None
    business_country: str | None = None
    business = doc.addresses.business if doc.addresses else None
    if business is not None:
        state = (business.stateOrCountry or "").strip().upper() or None
        state_ref = lookup(state) if state else None
        if (
            business.isForeignLocation in (0, None)
            and state_ref is not None
            and (state_ref.is_us_state_or_dc)
        ):
            business_country = "US"
        elif state_ref is not None:
            business_country = state_ref.iso_country
        else:
            country_code = (business.countryCode or "").strip().upper() or None
            country_ref = lookup(country_code) if country_code else None
            business_country = country_ref.iso_country if country_ref else None
    return Domicile(
        incorporation_code=ref.code if ref else None,
        incorporation_jurisdiction=ref.name if ref else None,
        incorporation_country=ref.iso_country if ref else None,
        us_domiciled=ref.is_us_state_or_dc if ref else None,
        business_address_country=business_country,
    )


def _sec_date(value: str | None) -> date | None:
    if not value:
        return None
    parsed: date | None = None
    try:
        parsed = date.fromisoformat(value[:10])
    except ValueError:
        parsed = None
    return parsed


def ticker_pairs(doc: SubmissionsDoc) -> list[tuple[str, str | None]]:
    """``tickers[i]`` paired with ``exchanges[i]`` (A-07); exchange None when lengths differ."""
    aligned = len(doc.tickers) == len(doc.exchanges)
    pairs: list[tuple[str, str | None]] = []
    for index, raw in enumerate(doc.tickers):
        ticker = (raw or "").strip().upper()
        if not ticker or len(ticker) > 12 or not set(ticker) <= _TICKER_CHARS:
            continue
        exchange = doc.exchanges[index] if aligned else None
        pairs.append((ticker, exchange.strip() if exchange and exchange.strip() else None))
    return pairs


def _valid_sic(value: str | None) -> str | None:
    return value if value is not None and len(value) == 4 and value.isdigit() else None


def _valid_fye(value: str | None) -> str | None:
    if value is None or len(value) != 4 or not value.isdigit():
        return None
    month, day = int(value[:2]), int(value[2:])
    return value if 1 <= month <= 12 and 1 <= day <= 31 else None


def _schema_error(detail: str) -> SecError:
    return SecError(
        ErrorCode.SEC_SCHEMA_MISMATCH,
        retryable=False,
        user_message="The SEC filing history could not be read.",
        details={"reason": detail},
    )


def _normalize_cik(raw: str) -> str:
    value: str | None = None
    try:
        value = cik10(raw)
    except ValueError:
        value = None
    if value is None:
        raise ToolInputError(
            ErrorCode.INPUT_INVALID_ISSUER,
            retryable=False,
            user_message="A CIK must be 1 to 10 digits.",
        )
    return value


# --- bulk census helpers -------------------------------------------------------------------------

DOMICILE_US_STATE = "us_state_or_dc"
DOMICILE_US_TERRITORY = "us_territory"
DOMICILE_CODE_NOT_IN_US_REFERENCE = "code_not_in_us_reference"
DOMICILE_NOT_REPORTED = "not_reported"


def domicile_class(
    raw_code: str | None, lookup: Callable[[str], LocationCode | None]
) -> str:
    """Export-only label of the incorporation code (``issuer.us_domiciled`` is unchanged, D-08).

    ``code_not_in_us_reference`` means the reported code is not in ``ref_edgar_location_code``;
    with the complete US seed of migration 0016 (50 states, DC, five territories) such a code is a
    non-US EDGAR code, but ``us_domiciled`` stays NULL until the foreign codes are loaded.
    """
    code = (raw_code or "").strip().upper()
    if not code:
        return DOMICILE_NOT_REPORTED
    ref = lookup(code)
    if ref is None:
        return DOMICILE_CODE_NOT_IN_US_REFERENCE
    if ref.is_us_state_or_dc:
        return DOMICILE_US_STATE
    if ref.is_us_territory:
        return DOMICILE_US_TERRITORY
    return DOMICILE_CODE_NOT_IN_US_REFERENCE


@dataclass(frozen=True)
class CandidateFacts:
    """SEC metadata of one bulk candidate, read from its submissions document (export input)."""

    cik: str
    name: str
    former_names: tuple[tuple[str, str | None, str | None], ...]
    sic: str | None
    sic_description: str | None
    entity_type: str | None
    tickers: tuple[str, ...]
    exchanges: tuple[str | None, ...]
    ticker_exchange_aligned: bool
    filer_category: str | None
    fiscal_year_end_mmdd: str | None
    state_of_incorporation_raw: str | None
    state_of_incorporation_description: str | None
    business_state_or_country_raw: str | None
    business_state_or_country_description: str | None
    business_is_foreign_location: int | None
    domicile: Domicile
    domicile_class: str
    reporting_status: SecReportingStatus
    last_periodic_filing_date: date | None
    latest_filing_date: date | None
    latest_filing_form: str | None
    recent_filing_count: int
    older_filing_pages: int
    listing_status: ExchangeListingStatus
    filings_readable: bool = True


def candidate_facts(
    doc: SubmissionsDoc,
    *,
    today: date,
    active_within_dates: int,
    lookup: Callable[[str], LocationCode | None],
) -> CandidateFacts:
    """Pure: the same helpers ``_apply`` uses (reporting status, listing, domicile, tickers)."""
    rows: list[SubmissionsFilingRow] = []
    readable = True
    try:
        rows = list(doc.filings.recent.rows())
    except ValueError:  # malformed filing arrays: reported, never guessed
        readable = False
    status, last_periodic = reporting_status(
        (FilingFact(r.form, r.filing_date) for r in rows),
        today,
        active_within_dates=active_within_dates,
        history_complete=not doc.filings.files,
    )
    latest = max(rows, key=lambda r: (r.filing_date, r.accession_number), default=None)
    pairs = ticker_pairs(doc)
    business = doc.addresses.business if doc.addresses else None
    sic = _valid_sic(doc.sic)
    return CandidateFacts(
        cik=doc.cik,
        name=doc.name.strip(),
        former_names=tuple(
            (f.name.strip(), f.from_, f.to) for f in doc.formerNames if f.name.strip()
        ),
        sic=sic,
        sic_description=(doc.sicDescription or "").strip() or None if sic else None,
        entity_type=doc.entityType,
        tickers=tuple(t for t, _ in pairs),
        exchanges=tuple(e for _, e in pairs),
        ticker_exchange_aligned=len(doc.tickers) == len(doc.exchanges),
        filer_category=doc.category,
        fiscal_year_end_mmdd=_valid_fye(doc.fiscalYearEnd),
        state_of_incorporation_raw=(doc.stateOfIncorporation or "").strip() or None,
        state_of_incorporation_description=(doc.stateOfIncorporationDescription or "").strip()
        or None,
        business_state_or_country_raw=(business.stateOrCountry or "").strip() or None
        if business
        else None,
        business_state_or_country_description=(business.stateOrCountryDescription or "").strip()
        or None
        if business
        else None,
        business_is_foreign_location=business.isForeignLocation if business else None,
        domicile=resolve_domicile(doc, lookup),
        domicile_class=domicile_class(doc.stateOfIncorporation, lookup),
        reporting_status=status,
        last_periodic_filing_date=last_periodic,
        latest_filing_date=latest.filing_date if latest else None,
        latest_filing_form=latest.form if latest else None,
        recent_filing_count=len(rows),
        older_filing_pages=len(doc.filings.files),
        listing_status=listing_status(doc.tickers, doc.exchanges),
        filings_readable=readable,
    )


CANDIDATE_REASONS = ("primary_sic_range", "supplemental_sic", "nominated", "known_issuer")


def candidate_reason(
    cik: str,
    sic: str | None,
    rules: EligibilityRules,
    *,
    known: Container[str],
    nominated: Container[str],
) -> str:
    """Why a record is a G §4.1 candidate; the SIC part takes precedence over identity."""
    if rules.sic_in_range(sic):
        return "primary_sic_range"
    if sic is not None and sic in rules.supplemental_sics:
        return "supplemental_sic"
    if cik in nominated:
        return "nominated"
    if cik in known:
        return "known_issuer"
    raise ValueError("not a discovery candidate")


@dataclass(frozen=True)
class BulkCandidateOutcome:
    """One candidate of a bulk run: where it came from and what the run did with it."""

    cik: str
    entry_name: str
    entry_sha256: str
    reason: str
    sic: str | None
    bucket: SicBucket
    outcome: str  # new | changed | unchanged | failed | preview
    facts: CandidateFacts
    artifact_id: UUID | None = None
    failure: str | None = None
    classification_before: IndustryClassification | None = None
    classification_after: IndustryClassification | None = None
    presence_before: DiscoveryPresence | None = None
    preview: Any = None  # RuleOutcome of a dry run (decision preview, nothing stored)


@dataclass(frozen=True)
class BulkDiscoveryOutcome:
    """A bulk run's contract summary plus the census details the catalogue export needs."""

    summary: DiscoveryRunSummary
    discovery_config: dict[str, Any]
    source_metadata: dict[str, Any]
    inspection: ArchiveInspection
    tally: CensusTally
    candidates: tuple[BulkCandidateOutcome, ...]
    census_only: tuple[BulkCandidateOutcome, ...]  # hard-excluded SIC filers: listed, not stored
    known_absent: tuple[str, ...]
    known_invalid: tuple[str, ...]
    excluded_by_sic: dict[str, int]
    reconciliation: tuple[dict[str, object], ...]
    candidate_set_sha256: str
    persisted: bool
    transitions: dict[str, int] = field(default_factory=dict)


def candidate_set_digest(rows: Iterable[tuple[str, str]]) -> str:
    """SHA-256 of the sorted ``(cik, entry_sha256)`` pairs: equal for runs over the same ZIP."""
    canonical = json.dumps(sorted(rows), separators=(",", ":"))
    return sha256_hex(canonical)


def _sic_key(record: CensusRecord) -> str:
    if record.bucket is SicBucket.missing or not record.sic:
        return "none"
    if record.bucket is SicBucket.invalid:
        return "invalid"
    return record.sic


def _transitions(candidates: Sequence[BulkCandidateOutcome]) -> dict[str, int]:
    """Run-over-run changes of the candidates (G §4.11; nothing is inferred for absent issuers)."""
    newly_eligible = left_eligible = became_excluded = review = reappeared = 0
    for c in candidates:
        before, after = c.classification_before, c.classification_after
        if after is None:
            continue
        if after in RESEARCH_CLASSES and (before is None or before not in RESEARCH_CLASSES):
            newly_eligible += 1
        if before in RESEARCH_CLASSES and after not in RESEARCH_CLASSES:
            left_eligible += 1
        if (
            before is not None
            and before is not IndustryClassification.excluded
            and after is IndustryClassification.excluded
        ):
            became_excluded += 1
        if after is IndustryClassification.review_required:
            review += 1
        if c.presence_before is DiscoveryPresence.missing_from_latest_run and c.outcome != "failed":
            reappeared += 1
    return {
        "newly_eligible": newly_eligible,
        "left_eligible": left_eligible,
        "became_excluded": became_excluded,
        "review_required": review,
        "reappeared": reappeared,
    }


def _file_digest(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


# --- service -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Applied:
    snapshot: IssuerSnapshot
    created: bool
    changed: bool


@dataclass(frozen=True)
class _Input:
    """One submissions document to apply, with how its snapshot artifact is registered."""

    doc: SubmissionsDoc
    source: str  # observation source: submissions_api | bulk_submissions_zip
    register: Callable[[UUID], UUID]  # issuer_id -> snapshot artifact id


class RuleBasedDiscoveryService:
    """``DiscoveryService`` (F §2.1) over the SEC client and the registry interfaces."""

    def __init__(
        self,
        *,
        repo: CatalogueRepository,
        sec: SecClient,
        filings: FilingRegistry,
        artifacts: ArtifactRegistry,
        eligibility: RuleBasedEligibilityService,
        eligibility_rules: EligibilityRules,
        availability_rules: AvailabilityRules,
        clock: Clock | None = None,
        candidate_ciks: Sequence[str] | Callable[[], Sequence[str]] = (),
        id_factory: Callable[[], UUID] = uuid4,
        bulk_policy: BulkZipPolicy | None = None,
        bulk_staging_dir: Path | None = None,
    ) -> None:
        self._bulk_policy = bulk_policy or BulkZipPolicy()
        self._bulk_staging = Path(bulk_staging_dir) if bulk_staging_dir is not None else None
        self._sec = sec
        self._repo = repo
        self._filings = filings
        self._artifacts = artifacts
        self._eligibility = eligibility
        self._rules = eligibility_rules
        self._avail = availability_rules
        self._clock = clock or SystemClock()
        self._candidates = candidate_ciks
        self._new_id = id_factory
        self._tz = ZoneInfo(availability_rules.timezone)

    # --- public interface -----------------------------------------------------------------

    def refresh_issuer(self, cik: str, *, history_since: date | None = None) -> IssuerSnapshot:
        cik = _normalize_cik(cik)
        submissions = self._sec.get_submissions(cik)
        return self._apply(
            cik, self._api_input(submissions), run_id=None, history_since=history_since
        ).snapshot

    def nominate(self, cik: str, rationale: str, reviewer: str) -> IssuerSnapshot:
        cik = _normalize_cik(cik)
        if not rationale.strip() or not reviewer.strip():
            raise ToolInputError(
                ErrorCode.TOOL_INPUT_INVALID,
                retryable=False,
                user_message="A nomination needs a rationale and a reviewer.",
            )
        submissions = self._sec.get_submissions(cik)
        note = f"nominated by {reviewer.strip()}: {rationale.strip()}"
        return self._apply(
            cik,
            self._api_input(submissions),
            run_id=None,
            history_since=None,
            presence=DiscoveryPresence.nominated,
            triggers=frozenset({"nomination_added"}),
            nomination_note=note,
        ).snapshot

    def run_discovery(
        self, source: DiscoverySource, *, dry_run: bool = False
    ) -> DiscoveryRunSummary:
        if source.kind is DiscoverySourceKind.bulk_submissions_zip:
            return self.run_bulk_census(dry_run=dry_run).summary
        return self._run_submissions_api(source, dry_run=dry_run)

    def _run_submissions_api(
        self, source: DiscoverySource, *, dry_run: bool
    ) -> DiscoveryRunSummary:
        run_id = self._new_id()
        started = self._clock.now()
        explicit, invalid = self._explicit_candidates()
        known = {issuer.cik: issuer for issuer in self._repo.list_issuers()}
        nominated = {
            cik
            for cik, issuer in known.items()
            if issuer.discovery_presence is DiscoveryPresence.nominated
        }
        universe = set(explicit) | nominated
        if self._rules.include_known_issuers:
            universe |= set(known)
        config: dict[str, object] = {
            "sic_range": [self._rules.sic_from, self._rules.sic_to],
            "hard_exclusions": sorted(self._rules.hard_exclusions),
            "supplemental_sics": sorted(self._rules.supplemental_sics),
            "include_known_issuers": self._rules.include_known_issuers,
            "explicit_candidates": len(explicit),
            "dry_run": dry_run,
        }
        record = DiscoveryRunRecord(
            run_id=run_id,
            source_kind=source.kind,
            status=RunLifecycleStatus.running,
            rules_version=self._rules.version,
            started_at=started,
            discovery_config=config,
            source_metadata={"source": SOURCE},
        )
        if not dry_run:
            self._repo.save_discovery_run(record)

        excluded: Counter[str] = Counter()
        by_sic: Counter[str] = Counter()
        counts = Counter(
            {"scanned": 0, "candidates": 0, "new": 0, "changed": 0, "missing": 0, "failed": 0}
        )
        accepted: list[str] = []
        for cik in sorted(universe):
            counts["scanned"] += 1
            submissions: SecJson[SubmissionsDoc] | None = None
            error: CIIError | None = None
            try:
                submissions = self._sec.get_submissions(cik)
            except CIIError as exc:
                error = exc
            if submissions is None:
                if error is not None and error.code is ErrorCode.SEC_HTTP_404 and cik in known:
                    counts["missing"] += 1
                    if not dry_run:
                        self._mark_missing(known[cik], run_id)
                else:
                    counts["failed"] += 1
                continue
            sic = _valid_sic(submissions.parsed.sic)
            is_known = cik in known or cik in nominated
            if not is_known and not self._rules.is_discovery_candidate(sic):
                excluded[sic or "none"] += 1
                continue
            counts["candidates"] += 1
            by_sic[sic or "none"] += 1
            accepted.append(cik)
            if dry_run:
                counts["new"] += 0 if cik in known else 1
                continue
            applied: _Applied | None = None
            try:
                applied = self._apply(
                    cik, self._api_input(submissions), run_id=run_id, history_since=None
                )
            except CIIError:
                applied = None
            if applied is None:
                counts["failed"] += 1
                continue
            counts["new"] += int(applied.created)
            counts["changed"] += int(applied.changed)

        summary_counts: dict[str, int | dict[str, int]] = dict(counts)
        summary_counts["invalid"] = invalid
        summary_counts["excluded_by_sic"] = dict(sorted(excluded.items()))
        summary_counts["by_sic"] = dict(sorted(by_sic.items()))
        if counts["failed"] and counts["failed"] == counts["scanned"]:
            status = RunLifecycleStatus.failed
        elif counts["failed"]:
            status = RunLifecycleStatus.partial
        else:
            status = RunLifecycleStatus.succeeded
        manifest_id = None if dry_run else self._register_manifest(run_id, accepted)
        finished = self._clock.now()
        final = replace(
            record,
            status=status,
            finished_at=finished,
            counts=summary_counts,
            candidate_manifest_artifact_id=manifest_id,
        )
        if not dry_run:
            self._repo.save_discovery_run(final)
        return DiscoveryRunSummary(
            run_id=run_id,
            source_kind=source.kind,
            status=status,
            rules_version=self._rules.version,
            dry_run=dry_run,
            started_at=started,
            finished_at=finished,
            counts=summary_counts,
            candidate_manifest_artifact_id=manifest_id,
        )

    # --- bulk census (ADR-0006 step 1; G §4.1) -------------------------------------------

    def run_bulk_census(self, *, dry_run: bool = False) -> BulkDiscoveryOutcome:
        """Download the census ZIP through ``SecClient`` and run discovery over it.

        A dry run downloads and reads the archive but writes nothing (no run row, no artifacts,
        no issuers): its candidates carry a rules preview (``evaluate_rules``) instead of a stored
        decision. Download or archive refusals are recorded as a failed run and re-raised so that
        the job queue can retry a retryable failure.
        """
        run_id = self._new_id()
        known, nominated = self._known_and_nominated()
        record = DiscoveryRunRecord(
            run_id=run_id,
            source_kind=DiscoverySourceKind.bulk_submissions_zip,
            status=RunLifecycleStatus.running,
            rules_version=self._rules.version,
            started_at=self._clock.now(),
            discovery_config=self._bulk_config(known, nominated, dry_run=dry_run),
            source_metadata={"source": BULK_SOURCE, "acquisition": "sec_bulk_download"},
        )
        if not dry_run:
            self._repo.save_discovery_run(record)
        parent = self._bulk_staging
        if parent is not None:
            parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.TemporaryDirectory(prefix="cii-bulk-", dir=parent) as staging:
            download: SecDownload | None = None
            error: CIIError | None = None
            try:
                download = self._sec.download_bulk_submissions(Path(staging))
            except CIIError as exc:
                error = exc
            if download is None:
                assert error is not None
                self._fail_bulk_run(record, error, dry_run=dry_run)
                raise error
            acquisition: dict[str, Any] = {
                "acquisition": "sec_bulk_download",
                "url": download.url,
                "retrieved_at": download.retrieved_at.isoformat(),
                "http_status": download.http_status,
                "etag": download.etag,
                "last_modified": download.last_modified,
                "content_type": download.content_type,
                "byte_size": download.byte_size,
                "sha256": download.sha256,
            }
            http = HttpProvenance(
                sec_source_url=download.url,
                retrieved_at=download.retrieved_at,
                http_status=download.http_status,
                etag=download.etag,
                last_modified=download.last_modified,
                content_type=download.content_type,
            )
            try:
                return self._process_bulk(
                    record,
                    download.staging_path,
                    acquisition,
                    http=http,
                    known=known,
                    nominated=nominated,
                    dry_run=dry_run,
                )
            finally:
                download.staging_path.unlink(missing_ok=True)  # the ZIP is never kept (ADR-0006)

    def census_local_snapshot(self, zip_path: Path) -> BulkDiscoveryOutcome:
        """Offline census of a ZIP already on local disk: no SEC request, nothing persisted.

        The outcome is labelled ``acquisition = local_file`` with the file's own SHA-256 and size;
        CII did not observe an SEC response for it, so no HTTP provenance is invented and every
        decision is a rules preview. Used for synthetic acceptance runs and offline replays.
        """
        path = Path(zip_path)
        digest, size = _file_digest(path)
        known, nominated = self._known_and_nominated()
        record = DiscoveryRunRecord(
            run_id=self._new_id(),
            source_kind=DiscoverySourceKind.bulk_submissions_zip,
            status=RunLifecycleStatus.running,
            rules_version=self._rules.version,
            started_at=self._clock.now(),
            discovery_config=self._bulk_config(known, nominated, dry_run=True),
            source_metadata={"source": BULK_SOURCE, "acquisition": "local_file"},
        )
        acquisition: dict[str, Any] = {
            "acquisition": "local_file",
            "file_name": path.name,
            "byte_size": size,
            "sha256": digest,
            "note": "local file; not an SEC response observed by CII",
        }
        return self._process_bulk(
            record, path, acquisition, http=None, known=known, nominated=nominated, dry_run=True
        )

    def _known_and_nominated(self) -> tuple[dict[str, IssuerRecord], frozenset[str]]:
        known = {issuer.cik: issuer for issuer in self._repo.list_issuers()}
        nominated = frozenset(
            cik
            for cik, issuer in known.items()
            if issuer.discovery_presence is DiscoveryPresence.nominated
        )
        return known, nominated

    def _bulk_config(
        self, known: dict[str, IssuerRecord], nominated: frozenset[str], *, dry_run: bool
    ) -> dict[str, Any]:
        return {
            "sic_range": [self._rules.sic_from, self._rules.sic_to],
            "hard_exclusions": sorted(self._rules.hard_exclusions),
            "supplemental_sics": sorted(self._rules.supplemental_sics),
            "include_known_issuers": self._rules.include_known_issuers,
            "known_issuers": len(known),
            "nominated_issuers": len(nominated),
            "nominations_source": "issuer.discovery_presence = nominated",
            "observation_source": BULK_SOURCE,
            "zip_limits": self._bulk_policy.as_config(),
            "dry_run": dry_run,
        }

    def _fail_bulk_run(
        self,
        record: DiscoveryRunRecord,
        error: CIIError,
        *,
        dry_run: bool,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        if dry_run:
            return
        detail = {
            key: value
            for key, value in error.details.items()
            if key in ("component", "failure", "http_status")
        }
        self._repo.save_discovery_run(
            replace(
                record,
                status=RunLifecycleStatus.failed,
                finished_at=self._clock.now(),
                source_metadata={**record.source_metadata, **(metadata or {})},
                error={"code": error.code.value, "retryable": error.retryable, **detail},
            )
        )

    def _process_bulk(
        self,
        record: DiscoveryRunRecord,
        zip_path: Path,
        acquisition: dict[str, Any],
        *,
        http: HttpProvenance | None,
        known: dict[str, IssuerRecord],
        nominated: frozenset[str],
        dry_run: bool,
    ) -> BulkDiscoveryOutcome:
        rules = self._rules
        predicate_known = frozenset(known) if rules.include_known_issuers else frozenset()
        reader = BulkCensusReader(
            zip_path,
            policy=self._bulk_policy,
            full_parse_ciks=predicate_known | nominated,
            is_candidate_sic=lambda sic: rules.is_discovery_candidate(_valid_sic(sic)),
            bucket_of=partial(
                sic_bucket,
                sic_from=rules.sic_from,
                sic_to=rules.sic_to,
                hard_exclusions=rules.hard_exclusions,
                supplemental=rules.supplemental_sics,
            ),
            report_buckets=frozenset({SicBucket.hard_excluded}),
        )
        archive_error: CIIError | None = None
        try:
            reader.open()
        except CIIError as exc:
            archive_error = exc
        if archive_error is not None:
            self._fail_bulk_run(record, archive_error, dry_run=dry_run, metadata=acquisition)
            raise archive_error

        today = self._clock.now().astimezone(self._tz).date()
        candidates: list[BulkCandidateOutcome] = []
        census_only: list[BulkCandidateOutcome] = []
        archive_ciks: set[str] = set()
        known_invalid: list[str] = []
        excluded: Counter[str] = Counter()
        by_sic: Counter[str] = Counter()
        completed = False
        try:
            with reader:
                for census in reader.records():
                    archive_ciks.add(census.cik)
                    if census.status is RecordStatus.invalid:
                        if census.cik in known:
                            known_invalid.append(census.cik)
                        continue
                    if census.status is RecordStatus.non_candidate:
                        excluded[_sic_key(census)] += 1
                        if census.parsed is not None and census.bucket is SicBucket.hard_excluded:
                            census_only.append(self._census_only(census, record.run_id, today))
                        continue
                    by_sic[_sic_key(census)] += 1
                    candidates.append(
                        self._bulk_candidate(
                            census,
                            record.run_id,
                            http,
                            known=predicate_known,
                            known_records=known,
                            nominated=nominated,
                            today=today,
                            dry_run=dry_run,
                        )
                    )
            completed = True
        finally:
            if not completed and not dry_run:
                interrupted = record.source_metadata | acquisition
                failed_record = replace(
                    record,
                    status=RunLifecycleStatus.failed,
                    finished_at=self._clock.now(),
                    source_metadata=interrupted,
                    error={"code": ErrorCode.TOOL_FAILED.value, "failure": "bulk_run_interrupted"},
                )
                try:
                    self._repo.save_discovery_run(failed_record)
                except CIIError:
                    pass  # the original failure propagates; the run row stays 'running'

        absent = tuple(sorted(set(known) - archive_ciks))
        newly_missing = 0
        if not dry_run:
            for cik in absent:
                if known[cik].discovery_presence is DiscoveryPresence.present:
                    self._mark_missing(known[cik], record.run_id)
                    newly_missing += 1
        return self._finish_bulk(
            record,
            reader,
            acquisition,
            candidates=tuple(candidates),
            census_only=tuple(census_only),
            known=known,
            absent=absent,
            known_invalid=tuple(sorted(known_invalid)),
            newly_missing=newly_missing,
            excluded=excluded,
            by_sic=by_sic,
            dry_run=dry_run,
        )

    def _bulk_candidate(
        self,
        census: CensusRecord,
        run_id: UUID,
        http: HttpProvenance | None,
        *,
        known: frozenset[str],
        known_records: dict[str, IssuerRecord],
        nominated: frozenset[str],
        today: date,
        dry_run: bool,
    ) -> BulkCandidateOutcome:
        parsed = census.parsed
        assert parsed is not None
        doc = parsed.doc
        sic = _valid_sic(census.sic)
        before = known_records.get(census.cik)
        facts = candidate_facts(
            doc,
            today=today,
            active_within_dates=self._avail.active_if_periodic_within_dates,
            lookup=self._repo.location_code,
        )
        base = BulkCandidateOutcome(
            cik=census.cik,
            entry_name=parsed.entry_name,
            entry_sha256=parsed.sha256,
            reason=candidate_reason(census.cik, sic, self._rules, known=known, nominated=nominated),
            sic=sic,
            bucket=census.bucket or SicBucket.missing,
            outcome="preview",
            facts=facts,
            classification_before=before.classification if before else None,
            presence_before=before.discovery_presence if before else None,
        )
        if dry_run:
            preview = self._preview(census, doc, run_id, nominated=census.cik in nominated)
            return replace(base, preview=preview, classification_after=preview.classification)
        assert http is not None
        applied: _Applied | None = None
        failure: str | None = None
        try:
            applied = self._apply(
                census.cik, self._bulk_input(parsed, http), run_id=run_id, history_since=None
            )
        except CIIError as exc:
            failure = str(exc.details.get("failure") or exc.details.get("reason") or exc.code.value)
        if applied is None:
            return replace(base, outcome="failed", failure=failure or "apply_failed")
        if applied.created:
            outcome = "new"
        elif applied.changed:
            outcome = "changed"
        else:
            outcome = "unchanged"
        return replace(
            base,
            outcome=outcome,
            artifact_id=applied.snapshot.latest_submissions_artifact_id,
            classification_after=applied.snapshot.issuer.classification,
        )

    def _preview(
        self, census: CensusRecord, doc: SubmissionsDoc, run_id: UUID, *, nominated: bool
    ) -> Any:
        sic = _valid_sic(census.sic)
        return evaluate_rules(
            EligibilityInputs(
                issuer_id=issuer_id_for(census.cik),
                cik=census.cik,
                conformed_name=doc.name.strip(),
                sic=sic,
                sic_description=doc.sicDescription if sic else None,
                entity_type=doc.entityType,
                nominated=nominated,
            ),
            self._rules,
            spot_check_seed=str(run_id),
        )

    def _census_only(self, census: CensusRecord, run_id: UUID, today: date) -> BulkCandidateOutcome:
        """A hard-excluded SIC filer (G §4.1 non-candidate): listed with its rule trace only."""
        parsed = census.parsed
        assert parsed is not None
        preview = self._preview(census, parsed.doc, run_id, nominated=False)
        return BulkCandidateOutcome(
            cik=census.cik,
            entry_name=parsed.entry_name,
            entry_sha256=parsed.sha256,
            reason="hard_excluded_sic",
            sic=_valid_sic(census.sic),
            bucket=census.bucket or SicBucket.missing,
            outcome="census_only",
            facts=candidate_facts(
                parsed.doc,
                today=today,
                active_within_dates=self._avail.active_if_periodic_within_dates,
                lookup=self._repo.location_code,
            ),
            classification_after=preview.classification,
            preview=preview,
        )

    def _finish_bulk(
        self,
        record: DiscoveryRunRecord,
        reader: BulkCensusReader,
        acquisition: dict[str, Any],
        *,
        candidates: tuple[BulkCandidateOutcome, ...],
        census_only: tuple[BulkCandidateOutcome, ...],
        known: dict[str, IssuerRecord],
        absent: tuple[str, ...],
        known_invalid: tuple[str, ...],
        newly_missing: int,
        excluded: Counter[str],
        by_sic: Counter[str],
        dry_run: bool,
    ) -> BulkDiscoveryOutcome:
        inspection, tally = reader.inspection, reader.tally
        outcomes = Counter(c.outcome for c in candidates)
        known_valid = len(set(known) & tally.valid_ciks)
        checks = list(reconciliation_checks(inspection, tally))
        service_checks: list[tuple[str, int, int]] = [
            ("candidates == census candidates", len(candidates), tally.candidates),
            (
                "candidates == new + changed + unchanged + failed + preview",
                len(candidates),
                sum(outcomes[k] for k in ("new", "changed", "unchanged", "failed", "preview")),
            ),
            (
                "known_issuers == known_valid + known_invalid + known_absent",
                len(known),
                known_valid + len(known_invalid) + len(absent),
            ),
        ]
        checks.extend(
            {"identity": name, "left": left, "right": right, "holds": left == right}
            for name, left, right in service_checks
        )
        failures = sum(1 for check in checks if not check["holds"])
        digest = candidate_set_digest((c.cik, c.entry_sha256) for c in candidates)
        transitions = _transitions(candidates)
        counts: dict[str, int | dict[str, int]] = {
            "scanned": tally.records_examined,
            "candidates": len(candidates),
            "new": outcomes["new"],
            "changed": outcomes["changed"],
            "unchanged": outcomes["unchanged"],
            "missing": len(absent),
            "missing_newly_marked": newly_missing,
            "failed": outcomes["failed"],
            "invalid": tally.invalid_records,
            "excluded_by_sic": dict(sorted(excluded.items())),
            "by_sic": dict(sorted(by_sic.items())),
            **inspection.as_counts(),
            "records_examined": tally.records_examined,
            "records_valid": tally.valid_records,
            "records_invalid": tally.invalid_records,
            "unique_valid_ciks": len(tally.valid_ciks),
            "decided_by_scan": tally.decided_by_scan,
            "decided_by_parse": tally.decided_by_parse,
            "sic_buckets": dict(sorted(tally.buckets.items())),
            "candidate_buckets": dict(sorted(tally.candidate_buckets.items())),
            "candidate_reasons": dict(sorted(Counter(c.reason for c in candidates).items())),
            "invalid_reasons": dict(sorted(tally.invalid_reasons.items())),
            "by_sic_all": dict(sorted(tally.by_sic_all.items())),
            "classification": dict(
                sorted(
                    Counter(
                        c.classification_after.value
                        for c in candidates
                        if c.classification_after is not None
                    ).items()
                )
            ),
            "hard_excluded_listed": len(census_only),
            "known_issuers": len(known),
            "known_valid_in_archive": known_valid,
            "known_absent_from_archive": len(absent),
            "known_invalid_in_archive": len(known_invalid),
            "reconciliation_failures": failures,
            **transitions,
        }
        descriptions = {
            sic: description
            for sic in sorted(tally.sic_descriptions)
            if (description := tally.description_of(sic)) is not None
        }
        metadata: dict[str, Any] = {
            **record.source_metadata,
            **acquisition,
            "archive": {
                "declared_entries": inspection.declared_entries,
                "entries_total": inspection.entries_total,
                "declared_uncompressed_bytes": inspection.declared_uncompressed_bytes,
                "declared_compressed_bytes": inspection.declared_compressed_bytes,
                "entry_mtime_min": inspection.entry_mtime_min,
                "entry_mtime_max": inspection.entry_mtime_max,
                "unexpected_samples": list(inspection.unexpected_samples),
            },
            "entry_naming_a24": (
                "verified"
                if inspection.unexpected_entries == 0 and inspection.unsafe_name_entries == 0
                else "exceptions_found"
            ),
            "reconciliation": checks,
            "candidate_set_sha256": digest,
            "sic_descriptions": descriptions,
        }
        if candidates and outcomes["failed"] == len(candidates):
            status = RunLifecycleStatus.failed
        elif (
            outcomes["failed"]
            or tally.invalid_records
            or inspection.unexpected_entries
            or inspection.unsafe_name_entries
            or failures
        ):
            status = RunLifecycleStatus.partial
        else:
            status = RunLifecycleStatus.succeeded
        manifest_id: UUID | None = None
        if not dry_run:
            manifest_id = self._register_bulk_manifest(
                record.run_id, metadata, candidates, tally, absent, digest
            )
        finished = self._clock.now()
        final = replace(
            record,
            status=status,
            finished_at=finished,
            source_metadata=metadata,
            counts=counts,
            candidate_manifest_artifact_id=manifest_id,
        )
        if not dry_run:
            self._repo.save_discovery_run(final)
        summary = DiscoveryRunSummary(
            run_id=record.run_id,
            source_kind=DiscoverySourceKind.bulk_submissions_zip,
            status=status,
            rules_version=self._rules.version,
            dry_run=dry_run,
            started_at=record.started_at,
            finished_at=finished,
            counts=counts,
            candidate_manifest_artifact_id=manifest_id,
        )
        return BulkDiscoveryOutcome(
            summary=summary,
            discovery_config=record.discovery_config,
            source_metadata=metadata,
            inspection=inspection,
            tally=tally,
            candidates=candidates,
            census_only=census_only,
            known_absent=absent,
            known_invalid=known_invalid,
            excluded_by_sic=dict(sorted(excluded.items())),
            reconciliation=tuple(checks),
            candidate_set_sha256=digest,
            persisted=not dry_run,
            transitions=transitions,
        )

    def _register_bulk_manifest(
        self,
        run_id: UUID,
        metadata: dict[str, Any],
        candidates: Sequence[BulkCandidateOutcome],
        tally: CensusTally,
        absent: Sequence[str],
        digest: str,
    ) -> UUID | None:
        payload = json.dumps(
            {
                "run_id": str(run_id),
                "source": BULK_SOURCE,
                "rules_version": self._rules.version,
                "archive_url": metadata.get("url"),
                "archive_sha256": metadata.get("sha256"),
                "archive_retrieved_at": metadata.get("retrieved_at"),
                "candidate_set_sha256": digest,
                "candidates": [
                    {
                        "cik": c.cik,
                        "entry_name": c.entry_name,
                        "entry_sha256": c.entry_sha256,
                        "artifact_id": str(c.artifact_id) if c.artifact_id else None,
                        "reason": c.reason,
                        "sic": c.sic,
                        "outcome": c.outcome,
                        "failure": c.failure,
                    }
                    for c in candidates
                ],
                "invalid_records": [
                    {"cik": cik, "reason": reason} for cik, reason in tally.invalid_entries
                ],
                "known_absent": list(absent),
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        config_hash = sha256_hex(json.dumps({"rules_version": self._rules.version}, sort_keys=True))
        artifact_id: UUID | None = None
        try:
            artifact = self._artifacts.register_derived(
                payload,
                artifact_type=ArtifactType.candidate_manifest,
                derived_from=None,
                producer=ProducerProvenance(
                    producer_name=_BULK_MANIFEST_PRODUCER,
                    producer_version=_BULK_MANIFEST_VERSION,
                    producer_config_hash=config_hash,
                ),
                mime_type="application/json",
            )
            artifact_id = artifact.artifact_id
        except CIIError:
            artifact_id = None  # the run stays valid; the manifest is an audit aid
        return artifact_id

    # --- internals ------------------------------------------------------------------------

    def _explicit_candidates(self) -> tuple[list[str], int]:
        raw = self._candidates() if callable(self._candidates) else self._candidates
        valid: list[str] = []
        invalid = 0
        for value in raw:
            normalized: str | None = None
            try:
                normalized = cik10(value)
            except ValueError:
                normalized = None
            if normalized is None:
                invalid += 1
            elif normalized not in valid:
                valid.append(normalized)
        return valid, invalid

    def _mark_missing(self, issuer: IssuerRecord, run_id: UUID) -> None:
        if issuer.discovery_presence is DiscoveryPresence.present:
            self._repo.save_issuer(
                replace(issuer, discovery_presence=DiscoveryPresence.missing_from_latest_run)
            )

    def _register_manifest(self, run_id: UUID, ciks: Sequence[str]) -> UUID | None:
        payload = json.dumps(
            {"run_id": str(run_id), "source": SOURCE, "candidate_ciks": list(ciks)},
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        config_hash = sha256_hex(json.dumps({"rules_version": self._rules.version}, sort_keys=True))
        artifact_id: UUID | None = None
        try:
            artifact = self._artifacts.register_derived(
                payload,
                artifact_type=ArtifactType.candidate_manifest,
                derived_from=None,
                producer=ProducerProvenance(
                    producer_name=_MANIFEST_PRODUCER,
                    producer_version=_MANIFEST_VERSION,
                    producer_config_hash=config_hash,
                ),
                mime_type="application/json",
            )
            artifact_id = artifact.artifact_id
        except CIIError:
            artifact_id = None  # the run stays valid; the manifest is an audit aid
        return artifact_id

    def _api_input(self, submissions: SecJson[SubmissionsDoc]) -> _Input:
        def register(issuer_id: UUID) -> UUID:
            if submissions.snapshot_artifact_id is not None:
                return submissions.snapshot_artifact_id
            return self._artifacts.register_original(
                submissions.download,
                artifact_type=ArtifactType.submissions_json,
                filing_id=None,
                issuer_id=issuer_id,
                document_name=None,
                sec_document_type=None,
            ).artifact_id

        return _Input(doc=submissions.parsed, source=SOURCE, register=register)

    def _bulk_input(self, entry: ParsedEntry, zip_http: HttpProvenance) -> _Input:
        provenance = zip_http.model_copy(update={"content_type": _EXTRACT_CONTENT_TYPE})

        def register(issuer_id: UUID) -> UUID:
            return self._artifacts.register_original_bytes(
                entry.raw,
                provenance=provenance,
                artifact_type=ArtifactType.bulk_candidate_extract,
                issuer_id=issuer_id,
                document_name=entry.entry_name,
            ).artifact_id

        return _Input(doc=entry.doc, source=BULK_SOURCE, register=register)

    def _apply(
        self,
        cik: str,
        source_input: _Input,
        *,
        run_id: UUID | None,
        history_since: date | None,
        presence: DiscoveryPresence | None = None,
        triggers: frozenset[str] = frozenset(),
        nomination_note: str | None = None,
    ) -> _Applied:
        doc = source_input.doc
        observation_source = source_input.source
        if doc.cik != cik:
            raise _schema_error("cik_mismatch")
        issuer_id = issuer_id_for(cik)
        now = self._clock.now()
        rows = self._rows(doc.filings.recent.rows)
        pages: list[SecJson[SubmissionsPage]] = []
        if history_since is not None:
            for file in doc.filings.files:
                if file.filingTo is None or file.filingTo >= history_since:
                    pages.append(self._sec.get_submissions_page(file.name))
        for page in pages:
            rows.extend(self._rows(page.parsed.rows))
        history_complete = len(pages) == len(doc.filings.files)

        existing = self._repo.get_issuer(issuer_id)
        today = now.astimezone(self._tz).date()
        status, last_periodic = reporting_status(
            (FilingFact(r.form, r.filing_date) for r in rows),
            today,
            active_within_dates=self._avail.active_if_periodic_within_dates,
            history_complete=history_complete,
        )
        pairs = ticker_pairs(doc)
        domicile = resolve_domicile(doc, self._repo.location_code)
        sic = _valid_sic(doc.sic)
        if presence is None:
            if existing is None or existing.discovery_presence is (
                DiscoveryPresence.missing_from_latest_run
            ):
                presence = DiscoveryPresence.present
            else:
                presence = existing.discovery_presence
        record = IssuerRecord(
            issuer_id=issuer_id,
            cik=cik,
            current_name=doc.name.strip(),
            first_seen_at=existing.first_seen_at if existing else now,
            last_seen_at=now,
            entity_type=doc.entityType,
            current_sic=sic,
            current_sic_description=doc.sicDescription if sic else None,
            filer_category=doc.category,
            fiscal_year_end_mmdd=_valid_fye(doc.fiscalYearEnd),
            incorporation_code=domicile.incorporation_code,
            incorporation_jurisdiction=domicile.incorporation_jurisdiction,
            incorporation_country=domicile.incorporation_country,
            business_address_country=domicile.business_address_country,
            us_domiciled=domicile.us_domiciled,
            domicile_rule_version=self._rules.domicile_rule_version,
            sec_reporting_status=status,
            last_periodic_filing_date=last_periodic,
            exchange_listing_status=listing_status(doc.tickers, doc.exchanges),
            discovery_presence=presence,
            first_discovery_run_id=(existing.first_discovery_run_id if existing else None)
            or run_id,
            last_seen_run_id=run_id or (existing.last_seen_run_id if existing else None),
            latest_submissions_artifact_id=(
                existing.latest_submissions_artifact_id if existing else None
            ),
        )
        if existing is None:
            self._repo.save_issuer(record)  # the artifact row references the issuer
        snapshot_id = source_input.register(issuer_id)
        record = replace(record, latest_submissions_artifact_id=snapshot_id)
        self._repo.save_issuer(record)

        self._repo.save_aliases(self._aliases(issuer_id, doc, now, source=observation_source))
        self._repo.apply_ticker_plan(
            issuer_id,
            plan_ticker_update(
                self._repo.list_ticker_observations(issuer_id),
                pairs,
                issuer_id=issuer_id,
                source=observation_source,
                now_at=now,
                new_id=self._new_id,
            ),
        )
        self._repo.apply_sic_plan(
            issuer_id,
            plan_sic_update(
                self._repo.list_sic_observations(issuer_id),
                sic,
                record.current_sic_description,
                issuer_id=issuer_id,
                source=observation_source,
                now_at=now,
                run_id=run_id,
                new_id=self._new_id,
            ),
        )
        tracked = set(self._avail.tracked_forms)
        self._filings.upsert_filings_from_submissions(
            issuer_id, cik, doc, snapshot_id, tracked_forms=tracked
        )
        for page in pages:
            page_snapshot = (
                page.snapshot_artifact_id
                or self._artifacts.register_original(
                    page.download,
                    artifact_type=ArtifactType.submissions_page_json,
                    filing_id=None,
                    issuer_id=issuer_id,
                    document_name=None,
                    sec_document_type=None,
                ).artifact_id
            )
            page_doc = doc.model_copy(
                update={"filings": SubmissionsFilings(recent=page.parsed, files=[])}
            )
            self._filings.upsert_filings_from_submissions(
                issuer_id, cik, page_doc, page_snapshot, tracked_forms=tracked
            )

        self._eligibility.evaluate_issuer(
            issuer_id, run_id=run_id, triggers=triggers, nomination_note=nomination_note
        )
        stored = self._repo.get_issuer(issuer_id)
        assert stored is not None
        changed = existing is not None and _material_fields(existing) != _material_fields(stored)
        return _Applied(
            snapshot=IssuerSnapshot(
                issuer=self.issuer_view(stored),
                latest_submissions_artifact_id=stored.latest_submissions_artifact_id,
            ),
            created=existing is None,
            changed=changed,
        )

    @staticmethod
    def _rows(produce: Callable[[], Iterable[SubmissionsFilingRow]]) -> list[SubmissionsFilingRow]:
        rows: list[SubmissionsFilingRow] | None = None
        try:
            rows = list(produce())
        except ValueError:
            rows = None
        if rows is None:
            raise _schema_error("submissions_arrays_invalid")
        return rows

    def _aliases(
        self, issuer_id: UUID, doc: SubmissionsDoc, now: datetime, *, source: str = SOURCE
    ) -> list[AliasRecord]:
        aliases = [
            AliasRecord(
                issuer_id=issuer_id,
                alias_type="current_name",
                name=doc.name.strip(),
                normalized_name=normalized_name(doc.name),
                sec_valid_from=None,
                sec_valid_to=None,
                source=source,
                first_observed_at=now,
                last_observed_at=now,
            )
        ]
        for former in doc.formerNames:
            if not former.name.strip() or not normalized_name(former.name):
                continue
            aliases.append(
                AliasRecord(
                    issuer_id=issuer_id,
                    alias_type="former_name",
                    name=former.name.strip(),
                    normalized_name=normalized_name(former.name),
                    sec_valid_from=_sec_date(former.from_),
                    sec_valid_to=_sec_date(former.to),
                    source=source,
                    first_observed_at=now,
                    last_observed_at=now,
                )
            )
        return aliases

    def issuer_view(self, rec: IssuerRecord) -> Issuer:
        decision = (
            self._repo.get_decision(rec.current_decision_id) if rec.current_decision_id else None
        )
        return issuer_contract(
            rec,
            self._repo.list_aliases(rec.issuer_id),
            self._repo.list_ticker_observations(rec.issuer_id),
            self._repo.list_sic_observations(rec.issuer_id),
            decision,
        )


def _material_fields(rec: IssuerRecord) -> tuple[object, ...]:
    return (
        rec.current_name,
        rec.current_sic,
        rec.entity_type,
        rec.sec_reporting_status,
        rec.exchange_listing_status,
        rec.us_domiciled,
        rec.classification,
        rec.business_category,
    )


def issuer_contract(
    rec: IssuerRecord,
    aliases: Sequence[AliasRecord],
    tickers: Sequence[TickerObservationRecord],
    sics: Sequence[SicObservationRecord],
    decision: EligibilityDecision | None,
) -> Issuer:
    return Issuer(
        issuer_id=rec.issuer_id,
        cik=rec.cik,
        current_name=rec.current_name,
        aliases=[
            NameAlias(
                alias_type="former_name" if a.alias_type == "former_name" else "current_name",
                name=a.name,
                sec_valid_from=a.sec_valid_from,
                sec_valid_to=a.sec_valid_to,
                first_observed_at=a.first_observed_at,
                last_observed_at=a.last_observed_at,
            )
            for a in aliases
        ],
        tickers=[
            TickerObservation(
                ticker=t.ticker,
                exchange=t.exchange,
                source=t.source,
                first_observed_at=t.first_observed_at,
                last_observed_at=t.last_observed_at,
                is_current=t.is_current,
            )
            for t in tickers
        ],
        sic_history=[
            SicObservation(
                sic=s.sic,
                sic_description=s.sic_description,
                source=s.source,
                first_observed_at=s.first_observed_at,
                last_observed_at=s.last_observed_at,
                is_current=s.is_current,
            )
            for s in sics
        ],
        entity_type=rec.entity_type,
        current_sic=rec.current_sic,
        current_sic_description=rec.current_sic_description,
        filer_category=rec.filer_category,
        fiscal_year_end_mmdd=rec.fiscal_year_end_mmdd,
        incorporation_code=rec.incorporation_code,
        incorporation_jurisdiction=rec.incorporation_jurisdiction,
        incorporation_country=rec.incorporation_country,
        business_address_country=rec.business_address_country,
        us_domiciled=rec.us_domiciled,
        domicile_rule_version=rec.domicile_rule_version,
        sec_reporting_status=rec.sec_reporting_status,
        last_periodic_filing_date=rec.last_periodic_filing_date,
        exchange_listing_status=rec.exchange_listing_status,
        classification=rec.classification,
        business_category=rec.business_category,
        current_decision=decision,
        discovery_presence=rec.discovery_presence,
        first_seen_at=rec.first_seen_at,
        last_seen_at=rec.last_seen_at,
    )


__all__ = [
    "BULK_SOURCE",
    "CANDIDATE_REASONS",
    "DOMICILE_CODE_NOT_IN_US_REFERENCE",
    "DOMICILE_NOT_REPORTED",
    "DOMICILE_US_STATE",
    "DOMICILE_US_TERRITORY",
    "BulkCandidateOutcome",
    "BulkDiscoveryOutcome",
    "CandidateFacts",
    "Domicile",
    "FilingFact",
    "RuleBasedDiscoveryService",
    "candidate_facts",
    "candidate_reason",
    "candidate_set_digest",
    "domicile_class",
    "issuer_contract",
    "listing_status",
    "plan_sic_update",
    "plan_ticker_update",
    "reporting_status",
    "resolve_domicile",
    "ticker_pairs",
]
