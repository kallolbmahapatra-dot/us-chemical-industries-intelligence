"""Evaluation operator CLI: ``python -m cii.cli.eval <command> ...`` (L §4.1; F §2.9).

Commands that need the database connect with ``CII_DATABASE_URL``, which for these commands must
name the ``cii_eval`` role (the only role that may write evaluation tables, migration 0014); the
database guards enforce every rule regardless of the role. Validation commands work offline.

    validate-bindings FILE          check a reviewed binding file against the dataset (offline)
    validate-golds FILE             check a reviewed gold file against the dataset (offline)
    load-cases                      load the 80 core cases into evaluation_case (idempotent)
    import-bindings FILE            store a binding file's rows as drafts
    freeze-bindings VERSION         freeze a complete binding_version
    import-golds FILE               store a gold file's rows as drafts (against frozen bindings)
    review-gold VERSION CASE --reviewer NAME
                                    record the second person's review of one gold
    freeze-golds VERSION            freeze a complete, sufficiently reviewed gold_version
    freeze SPEC_FILE --git-commit SHA
                                    record an evaluation freeze (FreezeSpec JSON/YAML)

Output is one JSON object on stdout; errors go to stderr with a non-zero exit code (2 for invalid
input, 3 for a refused evaluation operation, 4 for a missing database configuration). No command
prints a credential, a gold's content or any query text.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from cii.app_services.providers import build_database
from cii.config import ConfigurationError, Settings
from cii.contracts.errors import CIIError
from cii.contracts.evaluation import FreezeSpec
from cii.evaluation.dataset import (
    CoreDataset,
    DatasetError,
    load_core_cases,
    load_supplemental_case_ids,
)
from cii.evaluation.golds import (
    GoldFileError,
    PostgresGoldService,
    read_binding_file,
    read_gold_file,
    validate_binding_file,
    validate_gold_file,
)
from cii.evaluation.store import PostgresFreezeService, load_core_cases_into_database
from cii.platform.db import TransactionalDatabase

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "docs" / "evaluation" / "evaluation_dataset.json"
OVERLAY = ROOT / "docs" / "evaluation" / "evaluation_errata.v1.0.2.json"

EXIT_INVALID = 2
EXIT_REFUSED = 3
EXIT_NO_DATABASE = 4


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cii-eval", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("validate-bindings", "validate-golds", "import-bindings", "import-golds"):
        commands.add_parser(name).add_argument("file", type=Path)
    commands.add_parser("load-cases")
    commands.add_parser("freeze-bindings").add_argument("version")
    commands.add_parser("freeze-golds").add_argument("version")
    review = commands.add_parser("review-gold")
    review.add_argument("version")
    review.add_argument("case_id")
    review.add_argument("--reviewer", required=True)
    freeze = commands.add_parser("freeze")
    freeze.add_argument("spec", type=Path)
    freeze.add_argument("--git-commit", required=True)
    return parser


def _dataset() -> tuple[CoreDataset, tuple[str, ...]]:
    return load_core_cases(DATASET, OVERLAY), load_supplemental_case_ids(OVERLAY)


def _read_spec(path: Path) -> FreezeSpec:
    raw = path.read_text(encoding="utf-8")
    document: Any = yaml.safe_load(raw) if path.suffix.lower() in (".yaml", ".yml") else json.loads(raw)
    return FreezeSpec.model_validate(document)


def _run(args: argparse.Namespace, database: TransactionalDatabase | None) -> dict[str, Any]:
    dataset, supplemental = _dataset()
    command = args.command
    if command == "validate-bindings":
        bindings = read_binding_file(args.file)
        validate_binding_file(bindings, dataset, supplemental_ids=supplemental)
        return {"valid": True, "binding_version": bindings.binding_version, "bindings": len(bindings.bindings)}
    if command == "validate-golds":
        golds = read_gold_file(args.file)
        validate_gold_file(golds, dataset, supplemental_ids=supplemental)
        return {"valid": True, "gold_version": golds.gold_version, "golds": len(golds.golds)}
    if database is None:
        raise _NoDatabase
    if command == "load-cases":
        return {"inserted": load_core_cases_into_database(database, DATASET, OVERLAY)}
    if command == "freeze":
        record = PostgresFreezeService(database, git_commit=args.git_commit).freeze(_read_spec(args.spec))
        return {
            "freeze_id": str(record.freeze_id),
            "freeze_kind": record.freeze_kind.value,
            "config_hash": record.config_hash,
            "frozen_at": record.frozen_at.isoformat(),
        }
    service = PostgresGoldService(database, dataset, supplemental_ids=supplemental)
    if command == "import-bindings":
        return {"imported": service.import_bindings(read_binding_file(args.file))}
    if command == "freeze-bindings":
        outcome = service.freeze_bindings(args.version)
        return {"binding_version": outcome.version, "frozen": outcome.rows_frozen}
    if command == "import-golds":
        return {"imported": service.import_golds(read_gold_file(args.file))}
    if command == "review-gold":
        service.review_gold(args.version, args.case_id, reviewer=args.reviewer)
        return {"gold_version": args.version, "case_id": args.case_id, "status": "reviewed"}
    if command == "freeze-golds":
        outcome = service.freeze_golds(args.version)
        return {"gold_version": outcome.version, "frozen": outcome.rows_frozen}
    raise AssertionError(command)  # pragma: no cover - argparse restricts the commands


class _NoDatabase(Exception):
    pass


def main(argv: Sequence[str] | None = None, *, database: TransactionalDatabase | None = None) -> int:
    """Entry point; ``database`` replaces the configured database (tests only)."""
    args = _parser().parse_args(argv)
    owned: TransactionalDatabase | None = None
    if database is None and not args.command.startswith("validate-"):
        try:
            owned = build_database(Settings.from_env())
        except ConfigurationError as exc:
            # The message names the missing variable, never a value.
            print(f"configuration incomplete: {exc}", file=sys.stderr)
            return EXIT_NO_DATABASE
        database = owned
    try:
        result = _run(args, database)
    except _NoDatabase:
        print("CII_DATABASE_URL (the cii_eval role) is not configured", file=sys.stderr)
        return EXIT_NO_DATABASE
    except (GoldFileError, DatasetError, ValidationError, ValueError, OSError) as exc:
        message = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
        print(f"invalid input: {message}", file=sys.stderr)
        return EXIT_INVALID
    except CIIError as exc:
        print(json.dumps({"refused": exc.code.value, "message": exc.user_message}), file=sys.stderr)
        return EXIT_REFUSED
    finally:
        dispose = getattr(owned, "dispose", None)
        if callable(dispose):
            dispose()
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
