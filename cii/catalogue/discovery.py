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

* ``bulk_submissions_zip`` (ADR-0006 decision 1, the census): one download of SEC's nightly
  ``submissions.zip``; every ``CIK##########.json`` entry is scanned, a cheap byte scan of its
  ``"sic"`` value decides whether it is parsed (known and nominated CIKs are always parsed, and
  an entry without a ``"sic"`` key is parsed so the optimisation never decides eligibility alone);
  the ZIP is read with the streaming reader ``cii.catalogue.bulk_zip`` (``zipfile`` would hold
  its ~1M-entry central directory, ~790 MB, in memory);
  each candidate's raw entry is registered as a ``bulk_candidate_extract`` artifact and applied
  exactly like an API response; known issuers absent from the ZIP become
  ``missing_from_latest_run``. The ZIP itself is deleted after the run.
* ``submissions_api`` over an explicit candidate CIK list (constructor argument or
  ``CII_DISCOVERY_SEED_CIKS``), every known issuer and every nominated issuer (single-issuer
  refresh path).

Non-known CIKs outside the predicate are counted per SIC and not stored.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from cii.catalogue.bulk_zip import ZipEntry, iter_entries, read_entry
from cii.catalogue.eligibility import RuleBasedEligibilityService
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
    RunLifecycleStatus,
    SecReportingStatus,
)
from cii.contracts.errors import CIIError, SecError, ToolInputError
from cii.contracts.filing import (
    FilingQuery,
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
PERIODIC_FAMILIES = frozenset(
    {FormFamily.form_10k, FormFamily.form_10q, FormFamily.form_20f, FormFamily.form_40f}
)
_TICKER_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-")
_MANIFEST_PRODUCER = "cii.catalogue.discovery"
_MANIFEST_VERSION = "1.0.0"
BULK_SOURCE = "bulk_submissions_zip"
# Main entries only (``CIK##########.json``); ``...-submissions-NNN.json`` pages hold older filings.
_BULK_ENTRY = re.compile(r"^CIK([0-9]{10})\.json$")
_BULK_SIC = re.compile(rb'"sic"\s*:\s*"([^"]{0,8})"')
# ZIP safety limits (G §3.6): a submissions entry is tens of kilobytes to a few megabytes.
MAX_BULK_ENTRY_BYTES = 64 * 1024 * 1024
MAX_BULK_COMPRESSION_RATIO = 200
MAX_BULK_ENTRIES = 3_000_000
# SEC's submissions.zip was 1,578,485,771 bytes on 2026-11-28. The census stages it on local disk;
# a host with less free space than this fails the census run cleanly BEFORE downloading instead of
# running out of disk part-way (the Render Free instance's ephemeral disk size is not documented).
BULK_MIN_FREE_BYTES = 2_000_000_000


# --- pure helpers ------------------------------------------------------------------------------


def _entry_within_limits(info: ZipEntry) -> bool:
    """ZIP safety (G §3.6): bounded uncompressed size and compression ratio per entry."""
    return info.file_size <= MAX_BULK_ENTRY_BYTES and info.ratio <= MAX_BULK_COMPRESSION_RATIO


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


def resolve_domicile(
    doc: SubmissionsDoc,
    lookup: Callable[[str], LocationCode | None],
    *,
    header_state: str | None = None,
) -> Domicile:
    """G §4.6 (D-08). Unknown codes are not stored (FK to the reference table) and give None.

    ``header_state`` (domicile.v1+header_fallback) is the issuer's own ``STATE OF INCORPORATION`` from its most
    recent stored SGML filing header. It is used only when the submissions document has no
    incorporation code: SEC leaves ``stateOfIncorporation`` empty for some domestic filers (observed
    2026-11-28: Mosaic, Avient, Kronos Worldwide, Element Solutions, Coty, Arq), which hid them
    from the default US-domiciled catalogue although their filings state a US incorporation.
    """
    code = (doc.stateOfIncorporation or "").strip().upper() or None
    if code is None and header_state:
        code = header_state.strip().upper() or None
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


# --- service -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Applied:
    snapshot: IssuerSnapshot
    created: bool
    changed: bool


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
        staging_dir: Path | None = None,
        track_inactive_filings: bool = True,
    ) -> None:
        self._track_inactive_filings = track_inactive_filings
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
        self._staging_dir = staging_dir
        self._tz = ZoneInfo(availability_rules.timezone)

    # --- public interface -----------------------------------------------------------------

    def refresh_issuer(
        self, cik: str, *, history_since: date | None = None, max_age: timedelta | None = None
    ) -> IssuerSnapshot:
        """``max_age`` bounds how old a cached submissions response may be; ``timedelta(0)`` always asks SEC
        (a 304 is SEC's own answer that the cached body is current)."""
        cik = _normalize_cik(cik)
        submissions = self._sec.get_submissions(cik, max_age=max_age)
        return self._apply(cik, submissions, run_id=None, history_since=history_since).snapshot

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
            submissions,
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
            return self._run_bulk(source, dry_run=dry_run)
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
                applied = self._apply(cik, submissions, run_id=run_id, history_since=None)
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

    # --- the census (ADR-0006 decision 1) --------------------------------------------------

    def _run_bulk(self, source: DiscoverySource, *, dry_run: bool) -> DiscoveryRunSummary:
        run_id = self._new_id()
        started = self._clock.now()
        known = {issuer.cik: issuer for issuer in self._repo.list_issuers()}
        nominated = {
            cik
            for cik, issuer in known.items()
            if issuer.discovery_presence is DiscoveryPresence.nominated
        }
        config: dict[str, object] = {
            "sic_range": [self._rules.sic_from, self._rules.sic_to],
            "hard_exclusions": sorted(self._rules.hard_exclusions),
            "supplemental_sics": sorted(self._rules.supplemental_sics),
            "include_known_issuers": True,
            "dry_run": dry_run,
        }
        record = DiscoveryRunRecord(
            run_id=run_id,
            source_kind=source.kind,
            status=RunLifecycleStatus.running,
            rules_version=self._rules.version,
            started_at=started,
            discovery_config=config,
            source_metadata={"source": BULK_SOURCE},
        )
        if not dry_run:
            self._repo.save_discovery_run(record)
        excluded: Counter[str] = Counter()
        by_sic: Counter[str] = Counter()
        counts = Counter(
            {"scanned": 0, "candidates": 0, "new": 0, "changed": 0, "missing": 0, "failed": 0}
        )
        accepted: list[str] = []
        seen: set[str] = set()
        metadata: dict[str, object] = {"source": BULK_SOURCE}
        directory = Path(tempfile.mkdtemp(prefix="cii-bulk-", dir=self._staging_dir))
        try:
            free = shutil.disk_usage(directory).free
            metadata["staging_free_bytes"] = free
            if free < BULK_MIN_FREE_BYTES:
                raise CIIError(
                    ErrorCode.SEC_TOO_LARGE,  # too large for this host's free disk
                    retryable=False,
                    user_message="Not enough local disk to stage SEC's bulk submissions archive.",
                    details={"failure": "insufficient_disk", "free_bytes": free, "required_bytes": BULK_MIN_FREE_BYTES},
                )
            download = self._sec.download_bulk_submissions(directory)
            metadata.update(
                url=download.url,
                sha256=download.sha256,
                byte_size=download.byte_size,
                last_modified=download.last_modified,
                retrieved_at=download.retrieved_at.isoformat(),
            )
            with open(download.staging_path, "rb") as archive:
                for index, info in enumerate(iter_entries(archive)):
                    if index >= MAX_BULK_ENTRIES:
                        break
                    match = _BULK_ENTRY.fullmatch(info.name)
                    if match is None:
                        continue
                    counts["scanned"] += 1
                    cik = match.group(1)
                    seen.add(cik)
                    if not _entry_within_limits(info):
                        counts["failed"] += 1
                        continue
                    is_known = cik in known or cik in nominated
                    try:
                        raw = read_entry(archive, info)
                    except ValueError:
                        counts["failed"] += 1
                        continue
                    if not is_known:
                        scanned = _BULK_SIC.search(raw)
                        if scanned is not None:
                            sic = _valid_sic(scanned.group(1).decode("ascii", "replace"))
                            if not self._rules.is_discovery_candidate(sic):
                                excluded[sic or "none"] += 1
                                continue
                    doc: SubmissionsDoc | None = None
                    try:
                        doc = SubmissionsDoc.model_validate_json(raw)
                    except ValidationError:
                        doc = None
                    if doc is None:
                        counts["failed"] += 1
                        continue
                    sic = _valid_sic(doc.sic)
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
                            cik,
                            self._bulk_json(raw, doc, download, directory),
                            run_id=run_id,
                            history_since=None,
                            snapshot_type=ArtifactType.bulk_candidate_extract,
                        )
                    except CIIError:
                        applied = None
                    if applied is None:
                        counts["failed"] += 1
                        continue
                    counts["new"] += int(applied.created)
                    counts["changed"] += int(applied.changed)
            for cik, issuer in known.items():
                if cik not in seen:
                    counts["missing"] += 1
                    if not dry_run:
                        self._mark_missing(issuer, run_id)
        except CIIError as exc:
            metadata["error"] = exc.code.value
            counts["failed"] += 1
        finally:
            shutil.rmtree(directory, ignore_errors=True)  # the ZIP is never kept (ADR-0006)
        summary_counts: dict[str, int | dict[str, int]] = dict(counts)
        summary_counts["invalid"] = 0
        summary_counts["excluded_by_sic"] = dict(sorted(excluded.items()))
        summary_counts["by_sic"] = dict(sorted(by_sic.items()))
        if counts["scanned"] == 0 or (counts["failed"] and not counts["candidates"]):
            status = RunLifecycleStatus.failed
        elif counts["failed"]:
            status = RunLifecycleStatus.partial
        else:
            status = RunLifecycleStatus.succeeded
        manifest_id = None if dry_run else self._register_manifest(run_id, accepted)
        finished = self._clock.now()
        if not dry_run:
            self._repo.save_discovery_run(
                replace(
                    record,
                    status=status,
                    finished_at=finished,
                    counts=summary_counts,
                    source_metadata=metadata,
                    candidate_manifest_artifact_id=manifest_id,
                )
            )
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

    @staticmethod
    def _bulk_json(
        raw: bytes, doc: SubmissionsDoc, download: SecDownload, directory: Path
    ) -> SecJson[SubmissionsDoc]:
        """One ZIP entry as a registrable snapshot: its own bytes, the ZIP's HTTP provenance."""
        staged = directory / f"entry-{doc.cik}.json"
        staged.write_bytes(raw)
        entry = SecDownload(
            url=download.url,
            http_status=download.http_status,
            retrieved_at=download.retrieved_at,
            etag=download.etag,
            last_modified=download.last_modified,
            content_type="application/json",
            byte_size=len(raw),
            sha256=hashlib.sha256(raw).hexdigest(),
            staging_path=staged,
        )
        return SecJson[SubmissionsDoc](
            download=entry, from_cache=False, snapshot_artifact_id=None, parsed=doc
        )

    # --- internals ------------------------------------------------------------------------

    def _header_state(self, cik: str, issuer_id: UUID) -> str | None:
        """The issuer's own incorporation state from its latest stored filing header, if any."""
        try:
            filings = self._filings.list_filings(FilingQuery(issuer_ids=[issuer_id], limit=40))
        except CIIError:
            return None
        for filing in filings:  # newest first
            for filer in filing.header_filers:
                if filer.cik == cik and filer.state_of_incorporation:
                    return filer.state_of_incorporation
        return None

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

    def _apply(
        self,
        cik: str,
        submissions: SecJson[SubmissionsDoc],
        *,
        run_id: UUID | None,
        history_since: date | None,
        presence: DiscoveryPresence | None = None,
        triggers: frozenset[str] = frozenset(),
        nomination_note: str | None = None,
        snapshot_type: ArtifactType = ArtifactType.submissions_json,
    ) -> _Applied:
        doc = submissions.parsed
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
        domicile = resolve_domicile(
            doc, self._repo.location_code, header_state=self._header_state(cik, issuer_id)
        )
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
        snapshot_id = submissions.snapshot_artifact_id
        if snapshot_id is None:
            snapshot_id = self._artifacts.register_original(
                submissions.download,
                artifact_type=snapshot_type,
                filing_id=None,
                issuer_id=issuer_id,
                document_name=None,
                sec_document_type=None,
            ).artifact_id
        record = replace(record, latest_submissions_artifact_id=snapshot_id)
        self._repo.save_issuer(record)

        self._repo.save_aliases(self._aliases(issuer_id, doc, now))
        self._repo.apply_ticker_plan(
            issuer_id,
            plan_ticker_update(
                self._repo.list_ticker_observations(issuer_id),
                pairs,
                issuer_id=issuer_id,
                source=SOURCE,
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
                source=SOURCE,
                now_at=now,
                run_id=run_id,
                new_id=self._new_id,
            ),
        )
        tracked = set(self._avail.tracked_forms)
        if status is not SecReportingStatus.active and not self._track_inactive_filings:
            pages = []  # free-tier storage: no filing-row history for an issuer that is not SEC-active
        else:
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

    def _aliases(self, issuer_id: UUID, doc: SubmissionsDoc, now: datetime) -> list[AliasRecord]:
        aliases = [
            AliasRecord(
                issuer_id=issuer_id,
                alias_type="current_name",
                name=doc.name.strip(),
                normalized_name=normalized_name(doc.name),
                sec_valid_from=None,
                sec_valid_to=None,
                source=SOURCE,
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
                    source=SOURCE,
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
    "Domicile",
    "FilingFact",
    "RuleBasedDiscoveryService",
    "issuer_contract",
    "listing_status",
    "plan_sic_update",
    "plan_ticker_update",
    "reporting_status",
    "resolve_domicile",
    "ticker_pairs",
]
