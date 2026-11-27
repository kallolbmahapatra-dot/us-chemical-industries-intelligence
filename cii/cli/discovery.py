"""SEC chemical-issuer census CLI: ``python -m cii.cli.discovery <command> ...`` (ADR-0006; D-7).

    bulk-census --out DIR [--dry-run] [--preflight]
        LIVE. Downloads https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip
        once through the gated SEC client of the composed application, runs bulk discovery and
        writes the eight catalogue outputs (``cii.catalogue.census_export``) labelled
        ``real_sec_data``. Refused (exit 3) before anything is composed or requested unless
        ``CII_SEC_EGRESS_AUTHORIZED=true`` with a real ``CII_SEC_USER_AGENT_*`` contact. A stored
        run (no ``--dry-run``) also needs a database (``CII_DATABASE_URL``) and authorized artifact
        writes (``CII_OBJECT_STORE_*``; the ``local`` provider costs nothing), otherwise it is
        refused (exit 3) instead of producing a run whose every candidate fails.
        ``--preflight`` then runs the lightweight availability preflight for every catalogued
        core, adjacent and review-required candidate: ``AvailabilityService.refresh_batch`` with
        ``download_test = False`` (the filing registry from the census plus one Company Facts
        request per issuer; no document is downloaded).

    census-file ZIP --out DIR --label {synthetic_test_data,local_file_unverified}
        OFFLINE. Reads a ZIP already on disk with the same reader, predicate and rules. Nothing
        is persisted, no SEC request is possible (the SEC client is built with egress refused) and
        no HTTP provenance is invented: every decision is a rules preview.

Output is one JSON object on stdout; errors go to stderr with a non-zero exit code (2 invalid
input, 3 refused operation, 4 missing configuration). Nothing printed contains a credential.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from cii.app_services.composition import Application, UnconfiguredObjectStore, build_application
from cii.catalogue.census_export import (
    MANIFEST_JSON,
    build_census_catalogue,
    write_census_catalogue,
)
from cii.catalogue.discovery import BulkDiscoveryOutcome, RuleBasedDiscoveryService
from cii.catalogue.eligibility import RuleBasedEligibilityService
from cii.catalogue.location_codes import load_seed_location_codes
from cii.catalogue.repo import InMemoryCatalogueRepository
from cii.catalogue.rules import load_availability_rules, load_eligibility_rules
from cii.config import ConfigurationError, Settings
from cii.contracts.availability import AvailabilityBatchSummary, AvailabilityScope
from cii.contracts.enums import IndustryClassification, StorageProvider
from cii.contracts.errors import CIIError
from cii.contracts.ids import issuer_id_for
from cii.platform.clock import SystemClock
from cii.registry.artifacts import ArtifactRegistryService
from cii.registry.filings import FilingRegistryService
from cii.registry.repo import InMemoryArtifactStore, InMemoryFilingStore
from cii.sec.cache import InMemorySecCache
from cii.sec.client import HttpSecClient
from cii.sec.log import InMemorySecRequestLog
from cii.sec.urls import EdgarUrls

EXIT_INVALID = 2
EXIT_REFUSED = 3
EXIT_CONFIG = 4
PREFLIGHT_CLASSES = (
    IndustryClassification.core,
    IndustryClassification.adjacent,
    IndustryClassification.review_required,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m cii.cli.discovery")
    sub = parser.add_subparsers(dest="command", required=True)
    live = sub.add_parser("bulk-census", help="live census from the SEC bulk ZIP")
    live.add_argument("--out", required=True, type=Path)
    live.add_argument("--dry-run", action="store_true")
    live.add_argument("--preflight", action="store_true")
    offline = sub.add_parser("census-file", help="offline census of a ZIP on local disk")
    offline.add_argument("zip", type=Path)
    offline.add_argument("--out", required=True, type=Path)
    offline.add_argument(
        "--label", required=True, choices=("synthetic_test_data", "local_file_unverified")
    )
    return parser


def _fail(exit_code: int, message: str, **details: Any) -> int:
    print(json.dumps({"error": message, **details}, sort_keys=True), file=sys.stderr)
    return exit_code


def _result(outcome: BulkDiscoveryOutcome, out: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    return {
        "run_id": str(outcome.summary.run_id),
        "status": outcome.summary.status.value,
        "persisted": outcome.persisted,
        "data_label": manifest["data_label"],
        "source_sha256": outcome.source_metadata.get("sha256"),
        "candidates": outcome.summary.counts.get("candidates"),
        "records_examined": outcome.summary.counts.get("records_examined"),
        "all_checks_hold": manifest["all_checks_hold"],
        "out_dir": str(out),
        "files": sorted([*manifest["files"], MANIFEST_JSON]),
    }


def offline_discovery(staging: Path) -> RuleBasedDiscoveryService:
    """A discovery service that can read a local ZIP but can never reach SEC or store anything."""
    clock = SystemClock()
    urls = EdgarUrls()
    repo = InMemoryCatalogueRepository(load_seed_location_codes())
    filings = FilingRegistryService(InMemoryFilingStore(), urls=urls, clock=clock)
    artifacts = ArtifactRegistryService(
        InMemoryArtifactStore(),
        UnconfiguredObjectStore(),
        filings=filings,
        clock=clock,
        provider=StorageProvider.local,
        bucket="offline-census-unconfigured",
        writes_authorized=False,
    )
    rules = load_eligibility_rules()
    sec = HttpSecClient(
        user_agent="CII offline census (SEC egress refused)",
        egress_authorized=False,
        staging_dir=staging / "sec-staging",
        cache=InMemorySecCache(),
        request_log=InMemorySecRequestLog(),
        clock=clock,
        urls=urls,
    )
    return RuleBasedDiscoveryService(
        repo=repo,
        sec=sec,
        filings=filings,
        artifacts=artifacts,
        eligibility=RuleBasedEligibilityService(repo, rules, clock=clock, filings=filings),
        eligibility_rules=rules,
        availability_rules=load_availability_rules(),
        clock=clock,
    )


def _census_file(args: argparse.Namespace) -> int:
    path: Path = args.zip
    if not path.is_file():
        return _fail(EXIT_INVALID, "the ZIP file does not exist")
    with tempfile.TemporaryDirectory(prefix="cii-census-file-") as staging:
        discovery = offline_discovery(Path(staging))
        outcome: BulkDiscoveryOutcome | None = None
        error: CIIError | None = None
        try:
            outcome = discovery.census_local_snapshot(path)
        except CIIError as exc:
            error = exc
        if outcome is None:
            assert error is not None
            return _fail(EXIT_REFUSED, error.user_message, error_code=error.code.value)
    catalogue = build_census_catalogue(
        outcome,
        rules=load_eligibility_rules(),
        data_label=args.label,
        generated_at=SystemClock().now(),
    )
    manifest = write_census_catalogue(catalogue, args.out)
    print(json.dumps(_result(outcome, args.out, manifest), sort_keys=True))
    return 0


def _preflight_targets(app: Application, outcome: BulkDiscoveryOutcome) -> list[Any]:
    targets = []
    for candidate in outcome.candidates:
        issuer = app.catalogue_repo.get_issuer(issuer_id_for(candidate.cik))
        if issuer is not None and issuer.classification in PREFLIGHT_CLASSES:
            targets.append(issuer.issuer_id)
    return targets


def _bulk_census(args: argparse.Namespace) -> int:
    try:
        settings = Settings.from_env()
    except ConfigurationError as exc:
        return _fail(EXIT_CONFIG, "configuration is incomplete", reason=str(exc)[:200])
    if not settings.sec_egress_authorized:
        return _fail(
            EXIT_REFUSED,
            "SEC egress is not authorized (CII_SEC_EGRESS_AUTHORIZED); nothing was requested",
        )
    app = build_application(settings)
    try:
        if not args.dry_run:
            missing: list[str] = [
                k for k in ("object_store", "object_store_writes") if k in app.unavailable
            ]
            if app.database is None:
                missing.append("database")
            if missing:
                return _fail(
                    EXIT_REFUSED,
                    "a stored census needs a database and authorized artifact writes; "
                    "use --dry-run for a census that stores nothing",
                    missing=missing,
                )
        outcome: BulkDiscoveryOutcome | None = None
        error: CIIError | None = None
        try:
            outcome = app.discovery.run_bulk_census(dry_run=args.dry_run)
        except CIIError as exc:
            error = exc
        if outcome is None:
            assert error is not None
            return _fail(EXIT_REFUSED, error.user_message, error_code=error.code.value)
        preflight: AvailabilityBatchSummary | None = None
        if args.preflight and outcome.persisted:
            preflight = app.availability.refresh_batch(
                AvailabilityScope(issuer_ids=_preflight_targets(app, outcome), download_test=False)
            )
        catalogue = build_census_catalogue(
            outcome,
            rules=load_eligibility_rules(),
            data_label="real_sec_data",
            generated_at=app.clock.now(),
            repo=app.catalogue_repo if outcome.persisted else None,
            availability_of=app.availability.latest if preflight is not None else None,
            preflight=preflight,
        )
        manifest = write_census_catalogue(catalogue, args.out)
        print(json.dumps(_result(outcome, args.out, manifest), sort_keys=True))
        return 0
    finally:
        app.close()


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "census-file":
        return _census_file(args)
    return _bulk_census(args)


if __name__ == "__main__":  # pragma: no cover - module entry point
    sys.exit(main())


__all__ = ["main", "offline_discovery"]
