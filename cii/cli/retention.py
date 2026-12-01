"""Operator-run visitor-history retention preview/apply.

Preview is the default and performs SELECTs only. Applying requires the exact
confirmation phrase so a typo or an accidental invocation cannot delete data.
No scheduler or provider resource is created by this command.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from cii.app_services.composition import build_application
from cii.config import Settings
from cii.contracts.errors import CIIError
from cii.platform.retention import (
    DEFAULT_BATCH_SIZE,
    MAX_BATCH_SIZE,
    PostgresVisitorRetentionStore,
    VisitorRetentionService,
)

CONFIRMATION = "DELETE VISITOR HISTORY OLDER THAN 3 DAYS"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cii-retention", description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="delete eligible visitor sessions and UI history (requires --confirm)",
    )
    parser.add_argument(
        "--confirm",
        default="",
        help=f'exact phrase required with --apply: "{CONFIRMATION}"',
    )
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.apply and args.confirm != CONFIRMATION:
        print("Refusing to delete: exact --confirm phrase is required.", file=sys.stderr)
        return 2
    if not args.apply and args.confirm:
        print("--confirm is valid only with --apply.", file=sys.stderr)
        return 2
    if not 1 <= args.batch_size <= MAX_BATCH_SIZE:
        print(f"--batch-size must be between 1 and {MAX_BATCH_SIZE}.", file=sys.stderr)
        return 2
    try:
        app = build_application(Settings.from_env())
    except (CIIError, ValidationError, SQLAlchemyError, OSError, ValueError) as exc:
        print(f"Could not initialize CII retention: {type(exc).__name__}", file=sys.stderr)
        return 2
    try:
        if app.database is None:
            print("CII_DATABASE_URL is required; no retention work was performed.", file=sys.stderr)
            return 2
        store = PostgresVisitorRetentionStore(
            app.database, batch_size=args.batch_size, clock=app.clock
        )
        report = VisitorRetentionService(store, app.job_events, clock=app.clock).run(
            dry_run=not args.apply
        )
        print(json.dumps(asdict(report), default=str, sort_keys=True, indent=2))
        return 0
    except (CIIError, ValidationError, SQLAlchemyError, OSError, ValueError) as exc:
        print(f"Retention operation failed: {type(exc).__name__}", file=sys.stderr)
        if args.apply:
            print(
                "Batches committed before the failure stay deleted, each with its own audit event "
                "(cii.ingestion_event, stage 'gc', details rule 'visitor_history', scope 'batch'); "
                "no run summary was written. Rerunning is safe: it continues with what is still "
                "eligible.",
                file=sys.stderr,
            )
        return 1
    finally:
        app.close()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
