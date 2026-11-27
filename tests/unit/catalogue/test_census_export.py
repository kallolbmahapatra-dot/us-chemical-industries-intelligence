"""Master catalogue export of a bulk run (``cii.catalogue.census_export``).

Every census here is synthetic and every output is labelled ``synthetic_test_data``.
"""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from cii.catalogue.census_export import (
    EXCLUDED_CSV,
    MANIFEST_JSON,
    MASTER_COLUMNS,
    MASTER_CSV,
    MASTER_JSON,
    NOT_A_CLAIM,
    QUALIFICATION,
    REPORT_MD,
    REVIEW_CSV,
    SIC_CSV,
    SUMMARY_JSON,
    _consistency,
    build_census_catalogue,
    write_census_catalogue,
)
from cii.catalogue.discovery import BulkDiscoveryOutcome
from cii.contracts.availability import AvailabilityScope
from cii.contracts.enums import BusinessCategory, IndustryClassification
from cii.contracts.ids import issuer_id_for
from cii.contracts.issuer import EvidenceRef, ManualDecisionCommand
from tests.fakes.bulk_zip import scik, standard_census
from tests.unit.catalogue.support import ELIGIBILITY_RULES, NOW, World, make_world

LABEL = "synthetic_test_data"
ALL_FILES = (
    MASTER_CSV,
    MASTER_JSON,
    SUMMARY_JSON,
    SIC_CSV,
    REVIEW_CSV,
    EXCLUDED_CSV,
    MANIFEST_JSON,
    REPORT_MD,
)
# Section 7 of the task: every master row has at least these fields.
REQUIRED = (
    "cik",
    "company_name",
    "former_names",
    "sic",
    "sic_description",
    "tickers",
    "exchanges",
    "legal_domicile_class",
    "incorporation_jurisdiction",
    "sec_reporting_status",
    "latest_periodic_filing_date",
    "eligibility_tier",
    "business_category",
    "review_status",
    "eligibility_reason_codes",
    "source_snapshot_sha256",
    "last_discovery_timestamp",
    "entity_type",
    "rule_trace",
    "rules_version",
    "discovery_run_id",
    "source_artifact_id",
    "business_address_country",
)


def _run(*, dry_run: bool = False) -> tuple[World, BulkDiscoveryOutcome]:
    world = make_world()
    world.sec.bulk_zip = standard_census().build()
    return world, world.discovery.run_bulk_census(dry_run=dry_run)


def _export(world: World, outcome: BulkDiscoveryOutcome, out: Path, **kwargs: Any) -> Any:
    catalogue = build_census_catalogue(
        outcome,
        rules=ELIGIBILITY_RULES,
        data_label=LABEL,
        generated_at=NOW,
        repo=world.repo if outcome.persisted else None,
        **kwargs,
    )
    return catalogue, write_census_catalogue(catalogue, out)


def _csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_all_eight_outputs_are_written_and_hashed(tmp_path: Path) -> None:
    world, outcome = _run()
    _, manifest = _export(world, outcome, tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(ALL_FILES)
    assert manifest["all_checks_hold"] is True
    for name, entry in manifest["files"].items():
        assert entry["sha256"] == hashlib.sha256((tmp_path / name).read_bytes()).hexdigest()
    assert json.loads((tmp_path / MANIFEST_JSON).read_text()) == manifest


def test_csv_and_json_hold_the_same_cik_set_and_rows(tmp_path: Path) -> None:
    world, outcome = _run()
    catalogue, _ = _export(world, outcome, tmp_path)
    csv_rows = _csv(tmp_path / MASTER_CSV)
    json_doc = json.loads((tmp_path / MASTER_JSON).read_text())
    assert [r["cik"] for r in csv_rows] == [r["cik"] for r in json_doc["issuers"]]
    assert json_doc["issuer_count"] == len(csv_rows) == len(catalogue.rows) == 8
    for csv_row, json_row in zip(csv_rows, json_doc["issuers"], strict=True):
        for column in ("eligibility_tier", "sic", "company_name", "review_status"):
            assert csv_row[column] == (json_row[column] or "")
    assert list(csv_rows[0]) == list(MASTER_COLUMNS)


def test_the_master_has_every_required_field(tmp_path: Path) -> None:
    world, outcome = _run()
    catalogue, _ = _export(world, outcome, tmp_path)
    assert set(REQUIRED) <= set(MASTER_COLUMNS)
    resins = next(r for r in catalogue.rows if r["cik"] == scik(1))
    assert resins["company_name"] == "Synthetic Resins Inc"
    assert resins["eligibility_tier"] == "core" and resins["review_status"] == "auto_approved"
    assert resins["decision_source"] == "stored_decision"
    assert resins["persisted_in_catalogue"] is True
    assert resins["source_snapshot_sha256"] == outcome.source_metadata["sha256"]
    assert resins["rules_version"] == ELIGIBILITY_RULES.version
    assert resins["data_label"] == LABEL
    assert {e["rule_id"] for e in resins["rule_trace"]} >= {"DISCOVERY_SCOPE", "AUTO_APPROVAL"}


def test_candidates_and_hard_excluded_rows_are_all_preserved(tmp_path: Path) -> None:
    world, outcome = _run()
    catalogue, _ = _export(world, outcome, tmp_path)
    tiers = {r["cik"]: (r["eligibility_tier"], r["discovery_scope"]) for r in catalogue.rows}
    assert tiers[scik(1)] == ("core", "discovery_candidate")
    assert tiers[scik(2)] == ("adjacent", "discovery_candidate")
    assert tiers[scik(3)] == ("review_required", "discovery_candidate")
    assert tiers[scik(8)] == ("excluded", "discovery_candidate")
    assert tiers[scik(4)] == ("excluded", "census_only_hard_excluded_sic")
    assert scik(5) not in tiers and scik(6) not in tiers  # outside the range / no SIC
    review = [r["cik"] for r in _csv(tmp_path / REVIEW_CSV)]
    excluded = [r["cik"] for r in _csv(tmp_path / EXCLUDED_CSV)]
    assert review == [scik(3), scik(9)]
    assert excluded == [scik(4), scik(8)]
    pharma = next(r for r in catalogue.rows if r["cik"] == scik(4))
    assert pharma["persisted_in_catalogue"] is False
    assert pharma["eligibility_reason_codes"] == ["HR_SIC_PHARMA"]


def test_the_sic_reconciliation_counts_each_code(tmp_path: Path) -> None:
    world, outcome = _run()
    _export(world, outcome, tmp_path)
    rows = {r["sic"]: r for r in _csv(tmp_path / SIC_CSV)}
    assert rows["2821"]["master_rows"] == rows["2821"]["archive_records"] == "1"
    assert rows["2821"]["core"] == "1" and rows["2821"]["reconciles"] == "yes"
    assert rows["2834"]["sic_bucket"] == "hard_excluded" and rows["2834"]["excluded"] == "1"
    assert rows["2834"]["sic_description"] == "Pharmaceutical Preparations"
    assert rows["2890"]["master_rows"] == "0"
    assert rows["2890"]["sic_description"] == ""  # configured but unseen: never invented
    assert rows["TOTAL"]["master_rows"] == "8" and rows["TOTAL"]["reconciles"] == "yes"
    assert "6022" not in rows  # outside the range and not a known issuer


def test_counts_by_tier_domicile_and_status_are_summarised(tmp_path: Path) -> None:
    world, outcome = _run()
    catalogue, _ = _export(world, outcome, tmp_path)
    master = json.loads((tmp_path / SUMMARY_JSON).read_text())["master_catalogue"]
    assert master["by_eligibility_tier"] == {
        "adjacent": 1,
        "core": 3,
        "excluded": 2,
        "review_required": 2,
    }
    assert master["by_legal_domicile_class"] == {
        "code_not_in_us_reference": 1,
        "us_state_or_dc": 7,
    }
    assert master["by_sec_reporting_status"]["never_periodic"] == 1
    assert catalogue.summary["qualification"] == QUALIFICATION


def test_a_stored_manual_decision_is_exported_as_such(tmp_path: Path) -> None:
    world, _ = _run()
    world.eligibility.record_manual_decision(
        ManualDecisionCommand(
            issuer_id=issuer_id_for(scik(3)),
            classification=IndustryClassification.core,
            business_category=BusinessCategory.specialty_chemicals,
            rationale="Synthetic reviewer: specialty chemicals manufacturer per Item 1.",
            evidence=[EvidenceRef(kind="reviewer_note", note="synthetic")],
            reviewer="synthetic-reviewer",
        )
    )
    outcome = world.discovery.run_bulk_census()
    catalogue, _ = _export(world, outcome, tmp_path)
    row = next(r for r in catalogue.rows if r["cik"] == scik(3))
    assert row["review_status"] == "manual_decision" and row["eligibility_tier"] == "core"
    assert row["decision_basis"] == "manual"


def test_a_dry_run_exports_rule_previews_and_nothing_persisted(tmp_path: Path) -> None:
    world, outcome = _run(dry_run=True)
    catalogue, manifest = _export(world, outcome, tmp_path)
    assert manifest["all_checks_hold"] is True
    assert {r["decision_source"] for r in catalogue.rows} == {"rules_preview"}
    assert not any(r["persisted_in_catalogue"] for r in catalogue.rows)
    assert {r["availability_status"] for r in catalogue.rows} == {"not_assessed"}


def test_the_availability_preflight_downloads_nothing(tmp_path: Path) -> None:
    world, outcome = _run()
    targets = [issuer_id_for(c.cik) for c in outcome.candidates]
    batch = world.availability.refresh_batch(
        AvailabilityScope(issuer_ids=targets, download_test=False)
    )
    assert batch.issuers_total == 7
    assert world.ingestion.calls == []
    catalogue, _ = _export(
        world, outcome, tmp_path, availability_of=world.availability.latest, preflight=batch
    )
    resins = next(r for r in catalogue.rows if r["cik"] == scik(1))
    assert resins["availability_status"] == "assessed"
    assert (resins["tenk_count_365d"], resins["tenq_count_365d"]) == (1, 3)
    assert resins["latest_10k_filing_date_365d"] == "2026-02-20"
    pharma = next(r for r in catalogue.rows if r["cik"] == scik(4))
    assert pharma["availability_status"] == "not_assessed"  # never catalogued
    summary = catalogue.summary["availability"]
    assert summary["assessed"] == 7 and summary["preflight_batch"]["issuers_total"] == 7


def test_exports_are_deterministic(tmp_path: Path) -> None:
    world, outcome = _run()
    _export(world, outcome, tmp_path / "a")
    _export(world, outcome, tmp_path / "b")
    for name in ALL_FILES:
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()


def test_the_read_back_checks_detect_a_tampered_file(tmp_path: Path) -> None:
    world, outcome = _run()
    catalogue, _ = _export(world, outcome, tmp_path)
    master = tmp_path / MASTER_CSV
    lines = master.read_text(encoding="utf-8").splitlines(keepends=True)
    master.write_text("".join(lines[:-1]), encoding="utf-8")  # drop the last issuer
    failed = {c["check"] for c in _consistency(tmp_path, catalogue) if not c["holds"]}
    assert "master CSV and JSON list the same CIKs in the same order" in failed


def test_the_report_carries_the_label_and_the_qualification(tmp_path: Path) -> None:
    world, outcome = _run()
    _export(world, outcome, tmp_path)
    report = (tmp_path / REPORT_MD).read_text(encoding="utf-8")
    assert "SYNTHETIC TEST DATA" in report and "NOT an SEC census" in report
    assert QUALIFICATION in report and NOT_A_CLAIM in report
    assert "| 2834 | Pharmaceutical Preparations | hard_excluded |" in report


def test_a_label_is_required_and_a_stored_run_needs_the_repository() -> None:
    _world, outcome = _run()
    with pytest.raises(ValueError):
        build_census_catalogue(
            outcome, rules=ELIGIBILITY_RULES, data_label="real", generated_at=NOW
        )
    with pytest.raises(ValueError):
        build_census_catalogue(
            outcome, rules=ELIGIBILITY_RULES, data_label=LABEL, generated_at=NOW
        )
