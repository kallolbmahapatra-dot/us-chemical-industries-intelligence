"""Operator command: an availability-only refresh of every research-eligible issuer.

``python -m cii.cli.availability_refresh --dry-run``
``python -m cii.cli.availability_refresh --confirm-production --acknowledge-write-set``

Why this exists (remediation 2026-12-03, ``docs/verification/remediation_20261203/03_AVAILABILITY_REFRESH.md``):
the documented operator paths are broader than an availability refresh. The bootstrap ``corpus`` stage ingests
filings, and the worker's ``availability_refresh`` handler chains ``filing_ingest`` and ``index_build`` jobs and
would run any unrelated job already queued. This command does only the two approved service calls, issuer by
issuer, serially:

1. ``discovery.refresh_issuer(cik)``: the issuer's SEC submissions, fetched from SEC (never from a cache: the
   SEC response cache of this process is in memory and starts empty, so ``CII_WORK_DIR`` is ignored);
2. ``RuleBasedAvailabilityService.evaluate(issuer_id, download_test=True)``: the approved availability rules, unchanged.

What it never does: enqueue or run a job (``_queue_latest_ingest``, ``filing_ingest``, ``index_build``), ingest or
index a filing, touch Qdrant, run a migration, change configuration, or write ``financial_fact``. The production
composition projects every Company Facts snapshot into ``financial_fact`` (open issue E-12); this command builds the
same availability service with that projection switched off (``fact_projection=None``). The projection is
documented as having no effect on the availability result or tier.

Write set (declared, and refused without ``--acknowledge-write-set``): see ``WRITE_SET``. The download smoke test
and the Company Facts snapshot are part of the approved availability evaluation (G §5.4, §5.5): without the download
test every issuer's tier would fall to C (``data_tier`` requires ``primary_download == ok``), which would remove it
from research. Their writes are therefore declared rather than suppressed.

An issuer is counted as refreshed only when (a) SEC answered its submissions request with HTTP 200 in this process,
(b) the refresh and the evaluation raised nothing, and (c) the stored run is ``succeeded``. Anything else is a
failure: the issuer keeps its previous successful check and stays overdue, and the command exits 3 (partial).

Output: one JSON object per line on stdout while it runs (no secret, no document text), then a machine-readable
summary (``--summary-json``) and an operator report (``--report-md``).
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import logging
import os
import subprocess
import sys
import threading
import time
from collections import Counter
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from cii.app_services.composition import (
    Application,
    Overrides,
    build_application,
    secret_values,
)
from cii.app_services.jobs import research_refresh_issuers
from cii.catalogue.availability import RuleBasedAvailabilityService
from cii.catalogue.models import IssuerRecord
from cii.catalogue.rules import load_availability_rules
from cii.config import ConfigurationError, Settings
from cii.contracts.errors import CIIError
from cii.observability.logging import configure_logging
from cii.platform.tls import default_verified_context

_log = logging.getLogger(__name__)

EXIT_OK = 0
EXIT_PARTIAL = 3
EXIT_REFUSED = 78  # EX_CONFIG, as the start-up guard

WRITE_SET: tuple[str, ...] = (
    "sec_request_log: one row per SEC request (submissions, Company Facts, archive documents of the smoke test)",
    (
        "source_artifact + object storage: a submissions_json and a companyfacts_json snapshot per issuer when the "
        "content changed (content-addressed; unchanged content is not stored again); for the download smoke test, "
        "the filing header and primary document of the latest 10-K / 10-Q in the window when not already stored"
    ),
    (
        "issuer: last_seen_at, latest_submissions_artifact_id and the submissions-derived fields "
        "(name, filer category, fiscal year end, reporting and listing status)"
    ),
    "issuer_alias, issuer_ticker_observation, issuer_sic_observation: submissions-derived observations",
    (
        "filing, filing_issuer: rows for filings listed in the new submissions snapshot (registry metadata; no document "
        "is ingested, sectioned, chunked or indexed)"
    ),
    "filing (archive CIK) and filing_header_filer: when the smoke test resolves a filing's archive directory",
    "issuer_eligibility_decision: appended only if the submissions change an issuer's eligibility outcome",
    "ingestion_event: the smoke test's fetch / parse-smoke events",
    "availability_run: one row per evaluated issuer",
)
NOT_WRITTEN: tuple[str, ...] = (
    "financial_fact (the Company Facts projection is off in this command)",
    "ingestion_job (no job is enqueued, leased or run)",
    "document_section, document_chunk, dense_unit, corpus_* (no ingestion)",
    "index_manifest, chunk_index_entry and every Qdrant collection (no index operation; the vector store is never called)",
    "schema (no migration), configuration, retention, storage or provider settings",
)


# --- SEC evidence ------------------------------------------------------------------------------


class ObservingTransport(httpx.BaseTransport):
    """Delegates every request unchanged and remembers (host, path, status) of each response.

    Only observes: the SEC client's own rate limiter, retries, egress gate, size limits and logging all still
    apply, because they run in ``HttpSecClient`` before and after the transport.
    """

    def __init__(self, inner: httpx.BaseTransport) -> None:
        self._inner = inner
        self._lock = threading.Lock()
        self._seen: list[tuple[str, str, int]] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        response = self._inner.handle_request(request)
        with self._lock:
            self._seen.append((request.url.host, request.url.path, response.status_code))
        return response

    def close(self) -> None:
        self._inner.close()

    def mark(self) -> int:
        with self._lock:
            return len(self._seen)

    def since(self, mark: int) -> list[tuple[str, str, int]]:
        with self._lock:
            return list(self._seen[mark:])


def _default_transport() -> httpx.BaseTransport:
    # The same TLS policy as HttpSecClient's own client (system trust store, no ambient proxy settings).
    return httpx.HTTPTransport(verify=default_verified_context(), trust_env=False)


# --- per-issuer outcome --------------------------------------------------------------------------


@dataclasses.dataclass(slots=True)
class IssuerOutcome:
    cik: str
    name: str
    issuer_id: str
    status: str = "failed"  # "succeeded" | "failed"
    stage: str | None = (
        None  # where a failure happened: sec_submissions | availability | persistence
    )
    failure_code: str | None = None
    failure_reason: str | None = None
    retryable: bool | None = None
    submissions_http_status: int | None = None
    companyfacts_http_status: int | None = None
    sec_requests: int = 0
    availability_run_id: str | None = None
    run_status: str | None = None
    check_time: str | None = None
    published_tier: str | None = None
    previous_published_tier: str | None = None
    previous_last_success: str | None = None
    duration_ms: int = 0

    def as_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass(slots=True)
class RefreshSummary:
    started_at: str
    finished_at: str | None = None
    revision: str | None = None
    environment: str | None = None
    dry_run: bool = False
    issuers_total: int = 0
    succeeded: int = 0
    failed: int = 0
    complete: bool = False
    fact_projection_disabled: bool = True
    jobs_before: dict[str, int] = dataclasses.field(default_factory=dict)
    jobs_after: dict[str, int] = dataclasses.field(default_factory=dict)
    jobs_unchanged: bool | None = None
    tiers_before: dict[str, int] = dataclasses.field(default_factory=dict)
    tiers_after: dict[str, int] = dataclasses.field(default_factory=dict)
    tier_changes: list[dict[str, str | None]] = dataclasses.field(default_factory=list)
    issuers: list[IssuerOutcome] = dataclasses.field(default_factory=list)
    write_set: tuple[str, ...] = WRITE_SET
    not_written: tuple[str, ...] = NOT_WRITTEN

    def as_dict(self) -> dict[str, Any]:
        data = dataclasses.asdict(self)
        data["issuers"] = [issuer.as_dict() for issuer in self.issuers]
        data["failures"] = [
            {
                k: i.as_dict()[k]
                for k in ("cik", "name", "stage", "failure_code", "failure_reason", "retryable")
            }
            for i in self.issuers
            if i.status != "succeeded"
        ]
        return data


# --- the refresh ---------------------------------------------------------------------------------


Progress = Callable[[dict[str, Any]], None]


def _print_progress(event: dict[str, Any]) -> None:
    print(json.dumps(event, default=str), flush=True)


def _revision() -> str | None:
    for name in ("CII_VCS_REF", "RENDER_GIT_COMMIT", "GITHUB_SHA"):
        value = os.environ.get(name, "").strip()
        if value:
            return value
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None


def availability_only_service(app: Application) -> RuleBasedAvailabilityService:
    """The approved availability service, built from the application's own adapters, without the
    Company Facts -> ``financial_fact`` projection. Same class, same rules file, same SEC client,
    registry, ingestion smoke test and clock as the composition root."""
    return RuleBasedAvailabilityService(
        repo=app.catalogue_repo,
        rules=load_availability_rules(),
        filings=app.filings,
        sec=app.sec,
        facts=app.facts,
        artifacts=app.artifacts,
        ingestion=app.ingestion,
        clock=app.clock,
        fact_projection=None,
    )


def _job_counts(app: Application) -> dict[str, int]:
    counts: Counter[str] = Counter()
    offset = 0
    while True:
        page = app.jobs.list_jobs(limit=500, offset=offset)
        for job in page:
            counts[f"{job.job_type.value}:{job.status.value}"] += 1
        if len(page) < 500:
            break
        offset += 500
    counts["total"] = sum(counts.values())
    return dict(counts)


def _tier_counts(app: Application, issuers: Sequence[IssuerRecord]) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for record in issuers:
        latest = app.catalogue_repo.latest_successful_availability(record.issuer_id)
        counts[latest.result.published_tier.value if latest else "none"] += 1
    return dict(counts)


def _status_of(seen: list[tuple[str, str, int]], path: str) -> int | None:
    statuses = [status for _host, p, status in seen if p == path]
    return statuses[-1] if statuses else None


def refresh_issuer_availability(
    app: Application,
    service: RuleBasedAvailabilityService,
    transport: ObservingTransport,
    record: IssuerRecord,
) -> IssuerOutcome:
    """One issuer: SEC submissions first, then the approved evaluation. Never raises."""
    outcome = IssuerOutcome(
        cik=record.cik, name=record.current_name, issuer_id=str(record.issuer_id)
    )
    previous = app.catalogue_repo.latest_successful_availability(record.issuer_id)
    if previous is not None:
        outcome.previous_published_tier = previous.result.published_tier.value
        outcome.previous_last_success = previous.result.check_time.isoformat()
    started = time.monotonic()
    mark = transport.mark()
    stage = "sec_submissions"
    try:
        app.discovery.refresh_issuer(record.cik)
        seen = transport.since(mark)
        outcome.submissions_http_status = _status_of(seen, f"/submissions/CIK{record.cik}.json")
        if outcome.submissions_http_status != 200:
            # Not a fresh SEC answer (served without a request, or anything but 200): not a refresh.
            outcome.stage = stage
            outcome.failure_code = "SUBMISSIONS_NOT_FETCHED"
            outcome.failure_reason = f"no HTTP 200 from SEC for the submissions request (status {outcome.submissions_http_status})"
            outcome.retryable = True
            return outcome
        stage = "availability"
        result = service.evaluate(record.issuer_id, download_test=True)
        outcome.availability_run_id = str(result.run_id)
        outcome.run_status = result.run_status
        outcome.check_time = result.check_time.isoformat()
        outcome.published_tier = result.published_tier.value
        stage = "persistence"
        stored = app.catalogue_repo.latest_availability(record.issuer_id)
        if stored is None or stored.result.run_id != result.run_id:
            outcome.stage = stage
            outcome.failure_code = "RUN_NOT_PERSISTED"
            outcome.failure_reason = (
                "the availability run was not found in the store after evaluation"
            )
            outcome.retryable = True
            return outcome
        if result.run_status != "succeeded":
            outcome.stage = "availability"
            outcome.failure_code = "RUN_NOT_SUCCEEDED"
            outcome.failure_reason = f"availability run status {result.run_status}"
            outcome.retryable = True
            return outcome
        outcome.status = "succeeded"
        return outcome
    except CIIError as exc:
        outcome.stage = stage
        outcome.failure_code = exc.code.value
        outcome.failure_reason = (exc.user_message or "")[:200]
        outcome.retryable = exc.retryable
        return outcome
    except Exception as exc:  # noqa: BLE001 - one issuer's failure never stops the others
        outcome.stage = stage
        outcome.failure_code = "UNEXPECTED_ERROR"
        outcome.failure_reason = type(exc).__name__  # no message: it could carry connection details
        outcome.retryable = True
        return outcome
    finally:
        seen = transport.since(mark)
        outcome.sec_requests = len(seen)
        outcome.companyfacts_http_status = _status_of(
            seen, f"/api/xbrl/companyfacts/CIK{record.cik}.json"
        )
        outcome.duration_ms = int((time.monotonic() - started) * 1000)


def preflight(settings: Settings, *, confirm_production: bool, dry_run: bool) -> list[str]:
    """Refusal reasons; empty when the command may run."""
    problems: list[str] = []
    if not settings.database_url:
        problems.append("no database is configured (CII_DATABASE_URL / CII_WORKER_DATABASE_URL)")
    if not dry_run:
        if not settings.sec_egress_authorized:
            problems.append("SEC egress is not authorized (CII_SEC_EGRESS_AUTHORIZED)")
        if not settings.object_store_writes_authorized:
            problems.append(
                "snapshot artifacts cannot be stored (CII_OBJECT_STORE_WRITE_AUTHORIZED_BUCKET must name the bucket)"
            )
    try:
        settings.sec_user_agent  # noqa: B018 - validates organisation and e-mail
    except ConfigurationError as exc:
        problems.append(f"SEC user agent: {exc}")
    if settings.environment == "production" and not confirm_production and not dry_run:
        problems.append("production refresh needs --confirm-production")
    return problems


def run_refresh(
    app: Application,
    transport: ObservingTransport,
    *,
    dry_run: bool = False,
    ciks: Sequence[str] = (),
    max_issuers: int | None = None,
    progress: Progress = _print_progress,
) -> RefreshSummary:
    summary = RefreshSummary(
        started_at=datetime.now(UTC).isoformat(),
        revision=_revision(),
        environment=app.settings.environment,
        dry_run=dry_run,
    )
    issuers = research_refresh_issuers(app.catalogue_repo)
    if ciks:
        wanted = {c.strip().zfill(10) for c in ciks}
        issuers = [i for i in issuers if i.cik in wanted]
    issuers.sort(key=lambda i: i.cik)
    if max_issuers is not None:
        issuers = issuers[:max_issuers]
    summary.issuers_total = len(issuers)
    summary.jobs_before = _job_counts(app)
    summary.tiers_before = _tier_counts(app, issuers)
    progress(
        {
            "event": "refresh_selected",
            "issuers": len(issuers),
            "jobs_before": summary.jobs_before,
            "tiers_before": summary.tiers_before,
            "dry_run": dry_run,
        }
    )
    if dry_run:
        for record in issuers:
            latest = app.catalogue_repo.latest_successful_availability(record.issuer_id)
            progress(
                {
                    "event": "would_refresh",
                    "cik": record.cik,
                    "name": record.current_name,
                    "last_success": latest.result.check_time.isoformat() if latest else None,
                }
            )
        summary.finished_at = datetime.now(UTC).isoformat()
        summary.jobs_after = _job_counts(app)
        summary.jobs_unchanged = summary.jobs_after == summary.jobs_before
        return summary
    service = availability_only_service(app)
    for index, record in enumerate(issuers, start=1):
        outcome = refresh_issuer_availability(app, service, transport, record)
        summary.issuers.append(outcome)
        progress(
            {
                "event": "issuer_refreshed",
                "n": index,
                "of": len(issuers),
                **{
                    k: v
                    for k, v in outcome.as_dict().items()
                    if k
                    in (
                        "cik",
                        "status",
                        "stage",
                        "failure_code",
                        "submissions_http_status",
                        "companyfacts_http_status",
                        "sec_requests",
                        "availability_run_id",
                        "published_tier",
                        "previous_published_tier",
                        "duration_ms",
                    )
                },
            }
        )
        if (
            outcome.published_tier
            and outcome.previous_published_tier
            and outcome.published_tier != outcome.previous_published_tier
        ):
            summary.tier_changes.append(
                {
                    "cik": outcome.cik,
                    "name": outcome.name,
                    "from": outcome.previous_published_tier,
                    "to": outcome.published_tier,
                }
            )
    summary.succeeded = sum(1 for i in summary.issuers if i.status == "succeeded")
    summary.failed = summary.issuers_total - summary.succeeded
    summary.complete = summary.failed == 0 and summary.issuers_total > 0
    summary.jobs_after = _job_counts(app)
    summary.jobs_unchanged = summary.jobs_after == summary.jobs_before
    summary.tiers_after = _tier_counts(app, issuers)
    summary.finished_at = datetime.now(UTC).isoformat()
    progress(
        {
            "event": "refresh_finished",
            "issuers": summary.issuers_total,
            "succeeded": summary.succeeded,
            "failed": summary.failed,
            "complete": summary.complete,
            "jobs_unchanged": summary.jobs_unchanged,
        }
    )
    return summary


def render_report(summary: RefreshSummary) -> str:
    """The operator-readable report (Markdown)."""
    data = summary.as_dict()
    if summary.dry_run:
        verdict = "DRY RUN - nothing was requested from SEC and nothing was written"
    elif summary.complete:
        verdict = (
            "COMPLETE - every selected issuer has a new, SEC-backed, succeeded availability run"
        )
    else:
        verdict = (
            f"PARTIAL - {summary.failed} of {summary.issuers_total} issuers were not refreshed; "
            "they keep their previous check and stay overdue"
        )
    lines = [
        "# Availability-only refresh report",
        "",
        f"**Result:** {verdict}",
        "",
        "| Item | Value |",
        "|---|---|",
        f"| Started (UTC) | {summary.started_at} |",
        f"| Finished (UTC) | {summary.finished_at} |",
        f"| Revision | `{summary.revision}` |",
        f"| Environment | {summary.environment} |",
        f"| Issuers selected (core/adjacent, SEC-active) | {summary.issuers_total} |",
        f"| Refreshed (HTTP 200 from SEC + succeeded run) | {summary.succeeded} |",
        f"| Failed or incomplete | {summary.failed} |",
        "| Company Facts -> financial_fact projection | off |",
        f"| Jobs before / after | {summary.jobs_before} / {summary.jobs_after} |",
        f"| Job queue unchanged | {summary.jobs_unchanged} |",
        f"| Published tiers before | {summary.tiers_before} |",
        f"| Published tiers after | {summary.tiers_after} |",
        "",
    ]
    if summary.tier_changes:
        lines += ["## Tier changes", "", "| CIK | Issuer | From | To |", "|---|---|---|---|"]
        lines += [
            f"| {c['cik']} | {c['name']} | {c['from']} | {c['to']} |" for c in summary.tier_changes
        ]
        lines.append("")
    if data["failures"]:
        lines += [
            "## Failures",
            "",
            "| CIK | Issuer | Stage | Code | Reason | Retryable |",
            "|---|---|---|---|---|---|",
        ]
        lines += [
            f"| {f['cik']} | {f['name']} | {f['stage']} | {f['failure_code']} | {f['failure_reason']} | {f['retryable']} |"
            for f in data["failures"]
        ]
        lines.append("")
    if summary.issuers:
        lines += [
            "## Issuers",
            "",
            "| CIK | Issuer | Status | Submissions HTTP | Company Facts HTTP | SEC requests | Run id | Check time (UTC) | Tier (prev -> new) |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        lines += [
            f"| {i.cik} | {i.name} | {i.status} | {i.submissions_http_status} | {i.companyfacts_http_status} | "
            f"{i.sec_requests} | `{i.availability_run_id}` | {i.check_time} | {i.previous_published_tier} -> {i.published_tier} |"
            for i in summary.issuers
        ]
        lines.append("")
    lines += ["## Declared write set", ""] + [f"- {w}" for w in summary.write_set]
    lines += ["", "## Not written", ""] + [f"- {w}" for w in summary.not_written] + [""]
    return "\n".join(lines)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cii-availability-refresh", description=__doc__.splitlines()[0]
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="select issuers and inspect the queue only: no SEC request, no write",
    )
    parser.add_argument(
        "--confirm-production", action="store_true", help="required when CII_ENVIRONMENT=production"
    )
    parser.add_argument(
        "--acknowledge-write-set",
        action="store_true",
        help="required for a real run: confirms the declared write set (printed by --dry-run)",
    )
    parser.add_argument(
        "--cik", action="append", default=[], help="limit to these CIKs (repeatable)"
    )
    parser.add_argument("--max-issuers", type=int, default=None, help="limit the number of issuers")
    parser.add_argument(
        "--summary-json", type=Path, default=None, help="write the machine-readable summary"
    )
    parser.add_argument("--report-md", type=Path, default=None, help="write the operator report")
    return parser


def settings_for_refresh(env: dict[str, str] | None = None) -> Settings:
    """The process settings, with the worker database role when configured and no persistent SEC cache."""
    source = dict(os.environ if env is None else env)
    worker_url = source.get("CII_WORKER_DATABASE_URL", "").strip()
    if worker_url:
        source["CII_DATABASE_URL"] = (
            worker_url  # catalogue writes need the cii_worker role, as the bootstrap
        )
    settings = Settings.from_env(source)
    # A persistent CII_WORK_DIR would let a cached submissions snapshot (TTL 12 h) stand in for an SEC request.
    return dataclasses.replace(settings, work_dir=None)


def main(
    argv: Sequence[str] | None = None,
    *,
    overrides: Overrides | None = None,
    env: dict[str, str] | None = None,
    progress: Progress = _print_progress,
    on_summary: Callable[[dict[str, Any]], None] | None = None,
) -> int:
    args = _parser().parse_args(argv)
    try:
        settings = settings_for_refresh(env)
    except ConfigurationError as exc:
        progress({"event": "refresh_refused", "reasons": [str(exc)]})
        return EXIT_REFUSED
    configure_logging(
        settings.log_level,
        secret_values=secret_values(settings),
        production=settings.environment == "production",
        stream=sys.stderr,
    )
    problems = preflight(settings, confirm_production=args.confirm_production, dry_run=args.dry_run)
    if not args.dry_run and not args.acknowledge_write_set:
        problems.append(
            "a real run needs --acknowledge-write-set (see the write set printed by --dry-run)"
        )
    if problems:
        progress({"event": "refresh_refused", "reasons": problems})
        return EXIT_REFUSED
    base = overrides or Overrides()
    transport = ObservingTransport(base.sec_transport or _default_transport())
    app = build_application(settings, overrides=dataclasses.replace(base, sec_transport=transport))
    try:
        if app.database is None and overrides is None:
            progress({"event": "refresh_refused", "reasons": ["the database is not reachable"]})
            return EXIT_REFUSED
        progress(
            {"event": "write_set", "writes": list(WRITE_SET), "not_written": list(NOT_WRITTEN)}
        )
        summary = run_refresh(
            app,
            transport,
            dry_run=args.dry_run,
            ciks=args.cik,
            max_issuers=args.max_issuers,
            progress=progress,
        )
    finally:
        app.close()
    if args.summary_json:
        args.summary_json.write_text(
            json.dumps(summary.as_dict(), indent=2, default=str), encoding="utf-8"
        )
    if args.report_md:
        args.report_md.write_text(render_report(summary), encoding="utf-8")
    if on_summary is not None:
        on_summary(summary.as_dict())
    if summary.dry_run or summary.complete:
        return EXIT_OK
    return EXIT_PARTIAL


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())


__all__ = [
    "NOT_WRITTEN",
    "WRITE_SET",
    "IssuerOutcome",
    "ObservingTransport",
    "RefreshSummary",
    "availability_only_service",
    "main",
    "preflight",
    "refresh_issuer_availability",
    "render_report",
    "run_refresh",
    "settings_for_refresh",
]
