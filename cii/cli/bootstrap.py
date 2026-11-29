"""Operator bootstrap: load the issuer corpus end to end and activate a serving index.

``python -m cii.cli.bootstrap [--forms 10-K] [--per-form 1] [--max-issuers N] [--skip-index]``

Why this exists: the application has every step of the pipeline (discovery, availability with the
XBRL Company Facts load, filing ingestion, index creation, build, verification and activation) but
no production caller strings them together. Discovery only scans the CIKs it is given, nothing
enqueues the first jobs, and ``create_index``/``verify``/``activate`` were reachable from tests only,
so a fresh deployment could never get a serving index and research chat stayed off.

This command runs the same sequence as the full-application test
(``tests/integration_app/second_issuer.py::run_two_issuer_pipeline``) over real issuers:

1. nominations (``config/issuer_nominations.v1.csv``: issuers whose SEC SIC is outside every
   discovery range, each with its filing evidence), then discovery over the seed universe
   (``config/discovery_seed_issuers.v1.yaml``, or ``CII_DISCOVERY_SEED_CIKS``) or, with ``--census``,
   over SEC's bulk submissions; the normal eligibility rules still decide who is a candidate;
2. availability for every discovered issuer (download smoke test and Company Facts -> facts);
3. ingestion of the most recent ``--per-form`` filings of each ``--forms`` family per issuer
   whose published tier is A or B;
4. the serving index: create (idempotent), queue every ingested filing, build until nothing is
   pending, verify, activate.

Every step is idempotent (content-addressed artifacts, deterministic ids, resumable builds), so a
rerun after an interruption continues where the previous run stopped. Every live-operation gate
still applies: without ``CII_SEC_EGRESS_AUTHORIZED``, the write-authorized bucket and the
write-authorized collection the corresponding step is refused with its gate's error.

Progress is reported as one JSON object per line on stdout (``event`` plus counts); no secret,
document text or prompt is printed. The final line has ``"event": "bootstrap_finished"``.
"""

from __future__ import annotations

import argparse
import csv
import dataclasses
import hashlib
import json
import logging
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any
from uuid import UUID

import yaml

from cii.app_services.composition import (
    DENSE_GENERATION,
    Application,
    build_application,
    secret_values,
)
from cii.catalogue.rules import Nomination, load_eligibility_rules, load_nominations
from cii.config import ConfigurationError, Settings
from cii.contracts.enums import (
    DiscoveryPresence,
    DiscoverySourceKind,
    FormFamily,
    IndexPurpose,
    IndexStatus,
    IndustryClassification,
    PublishedTier,
    RunLifecycleStatus,
    SecReportingStatus,
    StageStatus,
)
from cii.contracts.errors import CIIError
from cii.contracts.filing import FilingQuery
from cii.contracts.ids import issuer_id_for
from cii.contracts.indexing import IndexManifestRecord, IndexScope, IndexSpec
from cii.contracts.issuer import DiscoverySource
from cii.observability.logging import configure_logging

_log = logging.getLogger(__name__)

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SEED_FILE = REPOSITORY_ROOT / "config" / "discovery_seed_issuers.v1.yaml"
# Operator classification decisions for seed issuers the eligibility rules route to human review
# (G §4.8 review CSV, imported with ``EligibilityService.import_reviews``).
REVIEWS_FILE = REPOSITORY_ROOT / "config" / "classification_reviews.v1.csv"
REVIEWER = "cii-operator"
# Index generation of the current dense-unit planner. c2_v1_e1 was built with
# dense_unit_planner_v1; planner v2 (over-long sentences/rows split further) needs a new generation,
# so its plans are never mixed with v1 plans in one collection.
DEFAULT_INDEX_ID = "c2_v1_e2"
# The chunker whose chunks are cited (cii.app_services.public_views.PREFERRED_CHUNKERS[0]).
DEFAULT_CHUNKER_ID = "c2_section_recursive_v1"
# Qdrant BM25 parameters recorded on the manifest (read back by the hybrid retriever).
LEXICAL_CONFIG: dict[str, Any] = {
    "tokenizer": "word",
    "lowercase": True,
    "stemmer": "snowball_english",
    "stopwords": "english",
    "k": 1.2,
    "b": 0.75,
}
# H §3 canary: a fixed text embedded once when the index is created. The hash of its vector
# (rounded, so float noise does not change it) is recorded on the manifest; re-embedding the same
# text later and comparing the hash detects a silent model change at the provider.
CANARY_TEXT = (
    "CII embedding canary: a US chemical company reports net sales, segment operating income "
    "and cash flow from operations in its annual report on Form 10-K."
)
_PUBLISHABLE = (PublishedTier.A, PublishedTier.B)
_INGEST_TIERS = (*_PUBLISHABLE, PublishedTier.REVIEW_REQUIRED)
_MAX_BUILD_ROUNDS = 50

Progress = Callable[[dict[str, Any]], None]


def _print_progress(event: dict[str, Any]) -> None:
    print(json.dumps(event, default=str), flush=True)


def load_seed_ciks(path: Path = SEED_FILE) -> tuple[str, ...]:
    """The CIKs of the seed file, zero-padded to ten digits, in file order without duplicates."""
    document = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    entries = document.get("ciks") or []
    ciks: list[str] = []
    for entry in entries:
        raw = str(entry["cik"] if isinstance(entry, dict) else entry).strip()
        if not raw.isdigit() or len(raw) > 10:
            raise ConfigurationError(f"{path.name}: a CIK must be up to ten digits")
        ciks.append(raw.zfill(10))
    return tuple(dict.fromkeys(ciks))


def canary_hash(vector: Sequence[float]) -> str:
    rounded = ",".join(f"{value:.4f}" for value in vector)
    return hashlib.sha256(rounded.encode("ascii")).hexdigest()


@dataclasses.dataclass(frozen=True, slots=True)
class BootstrapPlan:
    # census: discover from SEC's bulk submissions.zip (ADR-0006); False: the seed CIK list
    census: bool = False
    forms: tuple[FormFamily, ...] = (FormFamily.form_10k,)
    per_form: int = 1
    max_issuers: int | None = None
    build_index: bool = True
    index_id: str = DEFAULT_INDEX_ID
    chunker_id: str = DEFAULT_CHUNKER_ID
    # False: build and verify the index but leave the serving index unchanged; activation is then a
    # separate, explicit step (``activate_verified_index``), so a gate can sit between them.
    activate: bool = True
    # True: skip nominations, discovery, availability and ingestion and index the filings already
    # ingested for publishable issuers (the ``index`` stage of the bootstrap role).
    index_only: bool = False


@dataclasses.dataclass
class BootstrapReport:
    nominated: int = 0
    discovered: int = 0
    evaluated: int = 0
    publishable: int = 0
    filings_selected: int = 0
    filings_ingested: int = 0
    filings_failed: int = 0
    index_status: str | None = None
    index_upserted: int = 0
    index_failed: int = 0
    errors: list[str] = dataclasses.field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


def _error_slug(exc: CIIError) -> str:
    failure = exc.details.get("failure") if isinstance(exc.details, dict) else None
    return f"{exc.code.value}" + (f":{failure}" if failure else "")


def run_bootstrap(
    app: Application,
    plan: BootstrapPlan,
    *,
    seed_ciks: Sequence[str],
    progress: Progress = _print_progress,
    nominations: Sequence[Nomination] = (),
) -> BootstrapReport:
    """Run the pipeline. ``nominations`` are the issuers of ``load_bootstrap_nominations()``; the
    entry points pass them, a caller with its own universe (a test, a dry run) passes none."""
    report = BootstrapReport()
    started = time.monotonic()

    def emit(event: str, **fields: Any) -> None:
        progress({"event": event, "elapsed_s": round(time.monotonic() - started, 1), **fields})

    if plan.index_only:
        selected = ingested_publishable_filings(app, plan)
        report.publishable = len({cik for cik, _ in selected})
        report.filings_ingested = len(selected)
        emit("index_inputs", issuers=report.publishable, filings=len(selected))
        return _index_stage(app, plan, [filing_id for _, filing_id in selected], report, emit)

    # 0. nominations: issuers outside every discovery SIC become candidates (never an override) ---
    _apply_nominations(app, nominations, emit, report)

    # 1. discovery ---------------------------------------------------------------------------
    if plan.census:
        emit("discovery_started", source="bulk_submissions_zip")
        summary = app.discovery.run_discovery(
            DiscoverySource(kind=DiscoverySourceKind.bulk_submissions_zip)
        )
    else:
        emit("discovery_started", source="submissions_api", seeds=len(seed_ciks))
        summary = app.discovery.run_discovery(
            DiscoverySource(kind=DiscoverySourceKind.submissions_api)
        )
    emit("discovery_finished", status=summary.status.value, counts=summary.counts)
    if plan.census and summary.status is RunLifecycleStatus.failed:
        # A failed census (e.g. the archive could not be staged) must not continue with a partial
        # universe: stop before availability and ingestion so nothing is loaded on that basis.
        report.errors.append("discovery: census failed")
        emit("bootstrap_finished", report=report.as_dict())
        return report
    known = {issuer.cik: issuer for issuer in app.catalogue_repo.list_issuers()}
    _import_reviews(app, set(known), emit, report)
    ciks = _evaluation_universe(app, plan, seed_ciks)
    report.discovered = len(known)
    if plan.max_issuers is not None:
        ciks = ciks[: plan.max_issuers]
    emit("evaluation_universe", issuers=len(ciks))

    # 2. availability (download test + Company Facts) ------------------------------------------
    tiers = {cik: _evaluate(app, cik, report, emit) for cik in ciks}
    report.evaluated = sum(1 for tier in tiers.values() if tier is not None)

    # 3. ingestion: publishable issuers, plus issuers awaiting classification review (their Item 1
    #    is the evidence for the review and for the keyword signals) ------------------------------
    to_ingest = [cik for cik, tier in tiers.items() if tier in _INGEST_TIERS]
    ingested_by_cik: dict[str, list[UUID]] = {}
    for cik in to_ingest:
        ingested_by_cik[cik] = _ingest_latest(app, plan, cik, report, emit)

    # 3b. eligibility again, now with the Item 1 excerpt; then availability for changed issuers,
    #     and domicile for issuers whose submissions omit it (their headers are now stored) -------
    for cik in to_ingest:
        issuer_id = issuer_id_for(cik)
        try:
            decision = app.eligibility.evaluate(issuer_id)
        except CIIError as exc:
            report.errors.append(f"eligibility {cik}: {_error_slug(exc)}")
            continue
        issuer = app.catalogue_repo.get_issuer(issuer_id)
        unknown_domicile = issuer is not None and issuer.us_domiciled is None
        if unknown_domicile:
            try:
                app.discovery.refresh_issuer(cik)
            except CIIError as exc:
                report.errors.append(f"domicile {cik}: {_error_slug(exc)}")
        if decision is not None or unknown_domicile:
            emit(
                "eligibility_reevaluated",
                cik=cik,
                classification=decision.classification.value if decision else None,
                reasons=list(decision.reason_codes)[:5] if decision else [],
            )
            tiers[cik] = _evaluate(app, cik, report, emit)
    publishable = [cik for cik, tier in tiers.items() if tier in _PUBLISHABLE]
    report.publishable = len(publishable)
    ingested = [fid for cik in publishable for fid in ingested_by_cik.get(cik, [])]

    # 4. serving index -------------------------------------------------------------------------
    if not plan.build_index:
        emit("bootstrap_finished", report=report.as_dict())
        return report
    return _index_stage(app, plan, ingested, report, emit)


def _index_stage(
    app: Application,
    plan: BootstrapPlan,
    ingested: Sequence[UUID],
    report: BootstrapReport,
    emit: Callable[..., None],
) -> BootstrapReport:
    service = app.index_service
    if service is None:
        reason = app.unavailable.get("retrieval", "retrieval is not configured")
        report.errors.append(f"index: {reason}")
        emit("index_unavailable", reason=reason)
        emit("bootstrap_finished", report=report.as_dict())
        return report
    if "dense_units" in app.unavailable:
        # Building without the budget and tokenizer would store permanently unprocessable plans.
        report.errors.append("index: " + app.unavailable["dense_units"])
        emit("index_unavailable", reason=app.unavailable["dense_units"])
        emit("bootstrap_finished", report=report.as_dict())
        return report
    try:
        _build_serving_index(app, plan, ingested, report, emit)
    except CIIError as exc:
        report.errors.append(f"index: {_error_slug(exc)}")
        emit("index_failed", error=_error_slug(exc))
    emit("bootstrap_finished", report=report.as_dict())
    return report


def _evaluation_universe(
    app: Application, plan: BootstrapPlan, seed_ciks: Sequence[str]
) -> list[str]:
    """Issuers whose availability is evaluated: every active operating candidate not excluded.

    Census runs evaluate the whole catalogue; seed runs keep their seed order, followed by the
    nominated issuers. Inactive issuers, non-operating entities and excluded classifications are
    reported, never evaluated.
    """
    issuers = {issuer.cik: issuer for issuer in app.catalogue_repo.list_issuers()}
    if plan.census:
        order = sorted(issuers)
    else:
        nominated = sorted(
            cik
            for cik, issuer in issuers.items()
            if issuer.discovery_presence is DiscoveryPresence.nominated
        )
        order = list(dict.fromkeys([*seed_ciks, *nominated]))
    universe: list[str] = []
    for cik in order:
        issuer = issuers.get(cik)
        if issuer is None:
            continue
        if issuer.sec_reporting_status is not SecReportingStatus.active:
            continue
        if issuer.entity_type not in (None, "operating"):
            continue
        if issuer.classification is IndustryClassification.excluded:
            continue
        universe.append(cik)
    return universe


def _evaluate(
    app: Application, cik: str, report: BootstrapReport, emit: Callable[..., None]
) -> PublishedTier | None:
    try:
        result = app.availability.evaluate(issuer_id_for(cik), download_test=True)
    except CIIError as exc:
        report.errors.append(f"availability {cik}: {_error_slug(exc)}")
        emit("availability_failed", cik=cik, error=_error_slug(exc))
        return None
    emit(
        "availability_evaluated",
        cik=cik,
        tier=result.published_tier.value,
        companyfacts=result.companyfacts_status.value,
        reasons=[reason.value for reason in result.failure_reasons][:5],
    )
    return result.published_tier


def _ingest_latest(
    app: Application,
    plan: BootstrapPlan,
    cik: str,
    report: BootstrapReport,
    emit: Callable[..., None],
) -> list[UUID]:
    ingested: list[UUID] = []
    issuer_id = issuer_id_for(cik)
    for family in plan.forms:
        filings = app.filings.list_filings(
            FilingQuery(issuer_ids=[issuer_id], form_families=[family], limit=25)
        )
        originals = [filing for filing in filings if not filing.is_amendment]
        for filing in originals[: plan.per_form]:
            report.filings_selected += 1
            error: str | None = None
            try:
                outcome = app.ingestion.ingest_filing(filing.filing_id)
                error = str(outcome.error_code) if outcome.error_code is not None else None
            except CIIError as exc:
                error = _error_slug(exc)
            if error is not None:
                report.filings_failed += 1
                report.errors.append(f"ingest {filing.accession_number}: {error}")
                emit("ingest_failed", cik=cik, accession=filing.accession_number, error=error)
                continue
            report.filings_ingested += 1
            ingested.append(filing.filing_id)
            emit(
                "filing_ingested",
                cik=cik,
                form=filing.form,
                accession=filing.accession_number,
                filing_date=filing.filing_date.isoformat(),
            )
    return ingested


def load_bootstrap_nominations() -> tuple[Nomination, ...]:
    """The nominated issuers named by the loaded eligibility rules (config/issuer_nominations.v1.csv)."""
    return load_nominations(load_eligibility_rules())


def _apply_nominations(
    app: Application,
    nominations: Sequence[Nomination],
    emit: Callable[..., None],
    report: BootstrapReport,
) -> None:
    """Nominate every listed issuer that is not yet a nominated candidate (idempotent).

    A nomination reads the issuer's SEC submissions and stores it with ``discovery_presence =
    nominated``; discovery then refreshes it like any known issuer. Its classification is still
    decided by the eligibility rules and the evidence-backed review, never by the nomination.
    """
    if not nominations:
        return
    known = {issuer.cik: issuer for issuer in app.catalogue_repo.list_issuers()}
    added = failed = 0
    for nomination in nominations:
        existing = known.get(nomination.cik)
        if existing is not None and existing.discovery_presence is DiscoveryPresence.nominated:
            continue
        try:
            app.discovery.nominate(nomination.cik, nomination.rationale, nomination.reviewer)
            added += 1
        except CIIError as exc:
            failed += 1
            report.errors.append(f"nomination {nomination.cik}: {_error_slug(exc)}")
    report.nominated = len(nominations) - failed
    emit("nominations_applied", listed=len(nominations), added=added, failed=failed)


def import_classification_reviews(app: Application) -> BootstrapReport:
    """Import the committed review decisions for every catalogued issuer (idempotent).

    The same step the bootstrap runs after discovery, for a caller that only refreshes issuers
    (a newly reviewed issuer becomes eligible without a full discovery run).
    """
    report = BootstrapReport()
    catalogued = {issuer.cik for issuer in app.catalogue_repo.list_issuers()}
    _import_reviews(app, catalogued, lambda _event, **_fields: None, report)
    return report


def _import_reviews(
    app: Application, catalogued: set[str], emit: Callable[..., None], report: BootstrapReport
) -> None:
    """Import the operator's reviewed classifications for catalogued issuers (idempotent)."""
    if not REVIEWS_FILE.is_file():
        return
    with REVIEWS_FILE.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = list(reader.fieldnames or [])
        rows = [row for row in reader if (row.get("cik") or "").strip().zfill(10) in catalogued]
    if not rows:
        return
    with tempfile.TemporaryDirectory(prefix="cii-reviews-") as directory:
        path = Path(directory) / "reviews.csv"
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        summary = app.eligibility.import_reviews(path, REVIEWER)
    emit(
        "classification_reviews_imported",
        rows=summary.rows_read,
        imported=summary.imported,
        skipped=summary.skipped,
        errors=summary.errors[:5],
    )
    report.errors.extend(f"reviews: {error}" for error in summary.errors)


def _build_serving_index(
    app: Application,
    plan: BootstrapPlan,
    filing_ids: Sequence[UUID],
    report: BootstrapReport,
    emit: Callable[..., None],
) -> None:
    service = app.index_service
    assert service is not None and app.embedder is not None
    existing: IndexManifestRecord | None
    try:
        existing = service.get_index(plan.index_id)
    except CIIError:
        existing = None  # index_unknown: create it
    if existing is None:
        if not plan.index_id.endswith(f"_e{DENSE_GENERATION}"):
            raise ConfigurationError(
                f"index id {plan.index_id!r} does not name dense generation e{DENSE_GENERATION}"
            )
        canary = app.embedder.embed([CANARY_TEXT], purpose="preflight")
        spec = IndexSpec(
            index_id=plan.index_id,
            purpose=IndexPurpose.serving,
            chunker_id=plan.chunker_id,
            embedding_model_id=app.settings.iit_embedding_model,
            embedding_dim=canary.dimension,
            embedding_canary_hash=canary_hash(canary.vectors[0]),
            lexical_config=LEXICAL_CONFIG,
        )
        record = service.create_index(spec)
        emit("index_created", index_id=record.index_id, collection=record.qdrant_collection)
    else:
        emit("index_exists", index_id=plan.index_id, status=existing.status.value)
    queued = service.enqueue_work_items(plan.index_id, filing_ids) if filing_ids else 0
    emit("index_queued", chunks=queued)
    for round_number in range(1, _MAX_BUILD_ROUNDS + 1):
        built = service.build(plan.index_id, IndexScope())
        report.index_upserted, report.index_failed = built.upserted, built.failed
        emit(
            "index_build_round",
            round=round_number,
            upserted=built.upserted,
            failed=built.failed,
            pending=built.pending,
            total=built.chunks_total,
        )
        if built.pending == 0:
            break
    verification = service.verify(plan.index_id)
    emit(
        "index_verified",
        ok=verification.ok,
        points=verification.point_count,
        expected=verification.expected_point_count,
        payload_mismatches=verification.payload_mismatches,
        text_hash_mismatches=verification.text_hash_mismatches,
    )
    if not verification.ok:
        report.index_status = "verification_failed"
        report.errors.append("index: verification failed")
        return
    if not plan.activate:
        record = service.get_index(plan.index_id)
        report.index_status = f"{record.status.value}_not_activated"
        emit("index_ready_not_activated", index_id=plan.index_id, status=record.status.value)
        return
    service.activate(plan.index_id)
    serving = service.serving_index()
    report.index_status = serving.status.value
    emit(
        "index_activated",
        index_id=serving.index_id,
        status=serving.status.value,
        serving=serving.is_serving_active,
    )
    if serving.status is not IndexStatus.ready:
        report.errors.append(f"index: status {serving.status.value} after activation")


def ingested_publishable_filings(app: Application, plan: BootstrapPlan) -> list[tuple[str, UUID]]:
    """``(cik, filing_id)`` of the latest ``plan.per_form`` original filings of each ``plan.forms``
    family whose ingestion succeeded, for every catalogued issuer that is core or adjacent and
    published at tier A or B (the same selection the corpus stage indexes)."""
    selected: list[tuple[str, UUID]] = []
    for issuer in sorted(app.catalogue_repo.list_issuers(), key=lambda i: i.cik):
        if issuer.classification not in (IndustryClassification.core, IndustryClassification.adjacent):
            continue
        if issuer.sec_reporting_status is not SecReportingStatus.active:
            continue
        try:
            tier = app.catalogue.get_entry(issuer.issuer_id).published_tier
        except CIIError:
            continue
        if tier not in _PUBLISHABLE:
            continue
        for family in plan.forms:
            filings = app.filings.list_filings(
                FilingQuery(issuer_ids=[issuer.issuer_id], form_families=[family], limit=25)
            )
            originals = [f for f in filings if not f.is_amendment][: plan.per_form]
            selected.extend(
                (issuer.cik, f.filing_id) for f in originals if f.stage_status.validate is StageStatus.succeeded
            )
    return selected


class ActivationRefused(RuntimeError):
    """The index may not become serving; ``reason`` is a stable slug."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


def activate_verified_index(
    app: Application,
    index_id: str,
    *,
    confirm: str,
    progress: Progress = _print_progress,
    expected_filing_ids: Sequence[UUID] | None = None,
) -> dict[str, Any]:
    """Make ``index_id`` the serving index, only if every gate holds (ADR-0019 §3):

    * ``confirm`` names exactly this index (an operator decision, not a default);
    * the manifest's dense configuration (planner, serializer, tokenizer id, budget, layout) is the
      one this deployment is configured with: generations are never mixed;
    * a fresh verification passes (Qdrant point count = upserted entries, payload and text-hash
      samples match) and the index is ``ready``;
    * every chunk entry is either upserted or failed with a reason code (none pending), at least
      one point exists, and every failure is an unembeddable-text reason (no embedding, storage or
      configuration failure);
    * when ``expected_filing_ids`` is given (the filings the index stage selected), every one of them
      has points in the index.

    The previous serving index is left in place (not deleted), so re-activating it stays possible.
    """
    if confirm != index_id:
        raise ActivationRefused("not_confirmed", "CII_BOOTSTRAP_ACTIVATE_INDEX must name the index to activate")
    service = app.index_service
    if service is None:
        raise ActivationRefused("retrieval_unavailable", app.unavailable.get("retrieval", "retrieval is not configured"))
    recorded = service.dense_config(index_id)
    expected = service.configured_dense_config()
    keys = ("planner_version", "serializer_version", "tokenizer_id", "token_budget", "layout", "generation")
    mismatched = [k for k in keys if getattr(recorded, k) != getattr(expected, k)]
    if mismatched:
        raise ActivationRefused(
            "generation_mismatch", "manifest dense configuration differs: " + ", ".join(mismatched)
        )
    summary = service.entry_summary(index_id)
    by_status = summary["by_status"]
    incomplete = by_status.get("pending", 0) + by_status.get("embedded", 0)
    unexpected_failures = {
        reason: count
        for reason, count in summary["failed_by_reason"].items()
        if reason not in summary["unembeddable_reasons"]
    }
    progress({"event": "activation_entry_summary", "index_id": index_id, "by_status": by_status,
              "failed_by_reason": summary["failed_by_reason"]})
    if incomplete:
        raise ActivationRefused("build_incomplete", f"{incomplete} chunk entries are not stored yet")
    if not by_status.get("upserted", 0):
        raise ActivationRefused("empty_index", "the index has no points")
    if unexpected_failures:
        raise ActivationRefused(
            "build_failures", "entries failed for reasons other than unembeddable text: "
            + ", ".join(f"{k}={v}" for k, v in sorted(unexpected_failures.items()))
        )
    if expected_filing_ids is not None:
        covered = set(summary["filings_with_points"])
        missing = [str(f) for f in expected_filing_ids if str(f) not in covered]
        if missing:
            raise ActivationRefused("filings_missing", f"{len(missing)} selected filings have no points")
    verification = service.verify(index_id)
    progress(
        {
            "event": "activation_verification",
            "index_id": index_id,
            "ok": verification.ok,
            "points": verification.point_count,
            "expected": verification.expected_point_count,
            "payload_mismatches": verification.payload_mismatches,
            "text_hash_mismatches": verification.text_hash_mismatches,
        }
    )
    if not verification.ok:
        raise ActivationRefused("verification_failed", "the index did not verify")
    record = service.get_index(index_id)
    if record.status is not IndexStatus.ready:
        raise ActivationRefused("not_ready", f"index status is {record.status.value}")
    before = None
    try:
        before = service.serving_index().index_id
    except CIIError:
        before = None
    service.activate(index_id)
    serving = service.serving_index()
    result = {
        "event": "index_activated",
        "index_id": serving.index_id,
        "previous_serving_index": before,
        "status": serving.status.value,
        "serving": serving.is_serving_active,
        "points": verification.point_count,
    }
    progress(result)
    return result


def build_bootstrap_application(env: dict[str, str] | None = None) -> tuple[Application, tuple[str, ...]]:
    settings = Settings.from_env(env)
    seeds = settings.discovery_seed_ciks or load_seed_ciks()
    if not settings.discovery_seed_ciks:
        settings = dataclasses.replace(settings, discovery_seed_ciks=seeds)
    return build_application(settings), seeds


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cii-bootstrap", description=__doc__.splitlines()[0])
    parser.add_argument("--forms", default="10-K", help="comma-separated form families (10-K,10-Q)")
    parser.add_argument("--per-form", type=int, default=1, help="filings per form family (1-8)")
    parser.add_argument("--max-issuers", type=int, default=None, help="limit the issuers evaluated")
    parser.add_argument("--skip-index", action="store_true", help="stop after ingestion")
    parser.add_argument(
        "--census",
        action="store_true",
        help="discover from SEC's bulk submissions.zip instead of the seed CIK list (ADR-0006)",
    )
    parser.add_argument("--index-id", default=DEFAULT_INDEX_ID)
    return parser


def plan_from_args(args: argparse.Namespace) -> BootstrapPlan:
    forms = tuple(FormFamily(part.strip()) for part in args.forms.split(",") if part.strip())
    if not forms or not all(f in (FormFamily.form_10k, FormFamily.form_10q) for f in forms):
        raise ConfigurationError("--forms must name 10-K and/or 10-Q")
    if not 1 <= args.per_form <= 8:
        raise ConfigurationError("--per-form must be between 1 and 8")
    return BootstrapPlan(
        census=args.census,
        forms=forms,
        per_form=args.per_form,
        max_issuers=args.max_issuers,
        build_index=not args.skip_index,
        index_id=args.index_id,
    )


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        plan = plan_from_args(args)
        app, seeds = build_bootstrap_application()
    except ConfigurationError as exc:
        print(json.dumps({"event": "configuration_error", "message": str(exc)}), file=sys.stderr)
        return 78
    configure_logging(
        app.settings.log_level,
        secret_values=secret_values(app.settings),
        production=app.settings.environment == "production",
        stream=sys.stderr,
    )
    try:
        report = run_bootstrap(
            app, plan, seed_ciks=seeds, nominations=load_bootstrap_nominations()
        )
    finally:
        app.close()
    return 0 if not report.errors else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
