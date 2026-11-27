"""Master catalogue export of one bulk discovery run (ADR-0006; G §4.1, §4.7, §5).

``build_census_catalogue`` turns a ``BulkDiscoveryOutcome`` into ONE canonical dataset of rows;
``write_census_catalogue`` writes every output from that dataset and then reads the files back to
prove that they agree:

=====================================  =========================================================
``sec_chemical_issuer_master.csv``     every row of the dataset (candidates and listed hard-
``sec_chemical_issuer_master.json``    excluded SIC filers), CSV and JSON of the same rows
``sec_chemical_sic_reconciliation.csv`` per SIC code: archive records, master rows, tiers
``sec_chemical_review_required.csv``   rows whose review status is ``review_required`` or
                                       ``spot_check`` (G §4.8 review queue semantics)
``sec_chemical_excluded.csv``          rows whose eligibility tier is ``excluded``
``sec_chemical_discovery_summary.json`` provenance, accounting, reconciliation, counts
``SEC_CHEMICAL_UNIVERSE_VERIFICATION_REPORT.md`` the human-readable report of the summary
``sec_chemical_discovery_manifest.json`` SHA-256, size and row count of every file above, and
                                       the read-back consistency checks
=====================================  =========================================================

Guarantees

* Nothing is computed twice: eligibility comes from the stored decision (persisted run) or from
  the rules preview of ``evaluate_rules`` (dry run, local file, hard-excluded census rows); SEC
  metadata comes from the candidate's own submissions document (``CandidateFacts``); availability
  from ``AvailabilityService.latest`` when a preflight ran. A missing value stays empty.
* Every output carries the caller's ``data_label`` (``real_sec_data``, ``synthetic_test_data`` or
  ``local_file_unverified``); the exporter never decides on its own that data is real.
* The qualification statement is fixed text: a census of one SEC snapshot under the CII rules,
  never "every chemical company in the United States".
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any
from uuid import UUID

from cii.catalogue.bulk import SicBucket, sic_bucket
from cii.catalogue.discovery import BulkCandidateOutcome, BulkDiscoveryOutcome
from cii.catalogue.eligibility import SPOT_CHECK_CODE
from cii.catalogue.repo import CatalogueRepository
from cii.catalogue.rules import EligibilityRules
from cii.contracts.availability import AvailabilityBatchSummary, AvailabilityResult
from cii.contracts.enums import DecisionBasis, IndustryClassification
from cii.contracts.ids import issuer_id_for

GENERATOR = "cii.catalogue.census_export"
GENERATOR_VERSION = "1.0.0"
DATA_LABELS = frozenset({"real_sec_data", "synthetic_test_data", "local_file_unverified"})

MASTER_CSV = "sec_chemical_issuer_master.csv"
MASTER_JSON = "sec_chemical_issuer_master.json"
SUMMARY_JSON = "sec_chemical_discovery_summary.json"
SIC_CSV = "sec_chemical_sic_reconciliation.csv"
REVIEW_CSV = "sec_chemical_review_required.csv"
EXCLUDED_CSV = "sec_chemical_excluded.csv"
MANIFEST_JSON = "sec_chemical_discovery_manifest.json"
REPORT_MD = "SEC_CHEMICAL_UNIVERSE_VERIFICATION_REPORT.md"

QUALIFICATION = (
    "Complete set of SEC filer records discovered from the specified SEC bulk submissions "
    "snapshot, filtered and classified under the documented CII SIC and eligibility rules."
)
NOT_A_CLAIM = (
    "This is not a list of every chemical company in the United States: SEC SIC is an initial "
    "discovery index, not a business taxonomy, and companies that do not file with SEC are absent."
)

MASTER_COLUMNS: tuple[str, ...] = (
    "cik",
    "company_name",
    "former_names",
    "sic",
    "sic_description",
    "sic_bucket",
    "discovery_scope",
    "discovery_reason",
    "entity_type",
    "tickers",
    "exchanges",
    "ticker_exchange_aligned",
    "exchange_listing_status",
    "legal_domicile_class",
    "incorporation_code_reported",
    "incorporation_description_reported",
    "incorporation_jurisdiction",
    "incorporation_country",
    "us_domiciled",
    "business_address_reported",
    "business_address_description_reported",
    "business_address_foreign_flag",
    "business_address_country",
    "filer_category",
    "fiscal_year_end_mmdd",
    "sec_reporting_status",
    "latest_periodic_filing_date",
    "latest_filing_date",
    "latest_filing_form",
    "recent_filing_count",
    "older_filing_pages",
    "eligibility_tier",
    "business_category",
    "review_status",
    "decision_basis",
    "decision_source",
    "rules_version",
    "eligibility_reason_codes",
    "suggested_category",
    "rule_trace",
    "availability_status",
    "availability_published_tier",
    "availability_check_time",
    "tenk_count_365d",
    "tenq_count_365d",
    "eightk_selected_count_365d",
    "latest_10k_filing_date_365d",
    "latest_10q_filing_date_365d",
    "companyfacts_status",
    "expected_coverage_status",
    "availability_reasons",
    "run_outcome",
    "run_failure",
    "persisted_in_catalogue",
    "discovery_run_id",
    "source_snapshot_sha256",
    "source_snapshot_retrieved_at",
    "entry_name",
    "entry_sha256",
    "source_artifact_id",
    "last_discovery_timestamp",
    "data_label",
)
SIC_COLUMNS: tuple[str, ...] = (
    "sic",
    "sic_description",
    "sic_bucket",
    "archive_records",
    "master_rows",
    "core",
    "adjacent",
    "review_required",
    "excluded",
    "not_classified",
    "persisted",
    "census_only",
    "reconciles",
)
_LIST_COLUMNS = frozenset(
    {"former_names", "tickers", "exchanges", "eligibility_reason_codes", "availability_reasons"}
)


@dataclass(frozen=True)
class CensusCatalogue:
    rows: tuple[dict[str, Any], ...]
    sic_rows: tuple[dict[str, Any], ...]
    summary: dict[str, Any]


@dataclass(frozen=True)
class _Decision:
    tier: str
    category: str | None
    basis: str | None
    source: str
    rules_version: str | None
    reason_codes: tuple[str, ...]
    trace: tuple[dict[str, Any], ...]
    suggested: str | None


def _plain(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (UUID, Decimal)):
        return str(value)
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        items = [_plain(v) for v in value]
        return sorted(items) if isinstance(value, (set, frozenset)) else items
    return value


def _suggested_from_trace(trace: Sequence[dict[str, Any]]) -> str | None:
    for entry in trace:
        outcome = str(entry.get("outcome", ""))
        if str(entry.get("rule_id", "")).startswith("KW_") and ":" in outcome:
            return outcome.split(":", 1)[1]
    return None


def _decision(
    candidate: BulkCandidateOutcome,
    *,
    persisted: bool,
    repo: CatalogueRepository | None,
) -> tuple[_Decision, dict[str, Any] | None]:
    """The row's eligibility: stored decision when persisted, else the rules preview."""
    if persisted and candidate.outcome != "census_only":
        assert repo is not None
        issuer = repo.get_issuer(issuer_id_for(candidate.cik))
        if issuer is None:
            return _Decision("not_classified", None, None, "none", None, (), (), None), None
        decision = (
            repo.get_decision(issuer.current_decision_id)
            if issuer.current_decision_id is not None
            else None
        )
        trace = tuple(_plain(e.model_dump()) for e in decision.rule_trace) if decision else ()
        stored = {
            "sec_reporting_status": issuer.sec_reporting_status.value,
            "latest_periodic_filing_date": issuer.last_periodic_filing_date,
            "us_domiciled": issuer.us_domiciled,
            "incorporation_jurisdiction": issuer.incorporation_jurisdiction,
            "incorporation_country": issuer.incorporation_country,
            "business_address_country": issuer.business_address_country,
            "exchange_listing_status": issuer.exchange_listing_status.value,
            "source_artifact_id": issuer.latest_submissions_artifact_id,
        }
        return (
            _Decision(
                tier=issuer.classification.value,
                category=issuer.business_category.value,
                basis=decision.decision_basis.value if decision else None,
                source="stored_decision",
                rules_version=decision.rules_version if decision else None,
                reason_codes=tuple(decision.reason_codes) if decision else (),
                trace=trace,
                suggested=_suggested_from_trace(trace),
            ),
            stored,
        )
    preview = candidate.preview
    if preview is None:
        return _Decision("not_classified", None, None, "none", None, (), (), None), None
    trace = tuple(_plain(e.model_dump()) for e in preview.rule_trace)
    return (
        _Decision(
            tier=preview.classification.value,
            category=preview.business_category.value,
            basis=DecisionBasis.rule.value,
            source="rules_preview",
            rules_version=None,
            reason_codes=tuple(preview.reason_codes),
            trace=trace,
            suggested=preview.suggested_category.value if preview.suggested_category else None,
        ),
        None,
    )


def _review_status(decision: _Decision) -> str:
    if decision.tier == "not_classified":
        return "not_classified"
    if decision.basis == DecisionBasis.manual.value:
        return "manual_decision"
    if decision.tier == IndustryClassification.review_required.value:
        return "review_required"
    if SPOT_CHECK_CODE in decision.reason_codes:
        return "spot_check"
    if decision.tier == IndustryClassification.excluded.value:
        return "excluded_by_rule"
    return "auto_approved"


def _availability_columns(result: AvailabilityResult | None) -> dict[str, Any]:
    if result is None:
        return {"availability_status": "not_assessed"}
    return {
        "availability_status": "assessed" if result.run_status == "succeeded" else "failed",
        "availability_published_tier": result.published_tier.value,
        "availability_check_time": result.check_time,
        "tenk_count_365d": result.tenk_count,
        "tenq_count_365d": result.tenq_count,
        "eightk_selected_count_365d": result.eightk_selected_count,
        "latest_10k_filing_date_365d": max(result.tenk_filing_dates, default=None),
        "latest_10q_filing_date_365d": max(result.tenq_filing_dates, default=None),
        "companyfacts_status": result.companyfacts_status.value,
        "expected_coverage_status": result.expected_coverage.status.value,
        "availability_reasons": [r.value for r in result.failure_reasons],
    }


def _row(
    candidate: BulkCandidateOutcome,
    outcome: BulkDiscoveryOutcome,
    *,
    repo: CatalogueRepository | None,
    availability_of: Callable[[UUID], AvailabilityResult | None] | None,
    data_label: str,
    discovered_at: datetime | None,
) -> dict[str, Any]:
    facts = candidate.facts
    decision, stored = _decision(candidate, persisted=outcome.persisted, repo=repo)
    persisted_row = outcome.persisted and candidate.outcome not in ("census_only",) and (
        stored is not None
    )
    domicile = facts.domicile
    row: dict[str, Any] = dict.fromkeys(MASTER_COLUMNS)
    row.update(
        {
            "cik": candidate.cik,
            "company_name": facts.name,
            "former_names": [
                {"name": name, "from": start, "to": end} for name, start, end in facts.former_names
            ],
            "sic": facts.sic,
            "sic_description": facts.sic_description,
            "sic_bucket": candidate.bucket.value,
            "discovery_scope": "census_only_hard_excluded_sic"
            if candidate.outcome == "census_only"
            else "discovery_candidate",
            "discovery_reason": candidate.reason,
            "entity_type": facts.entity_type,
            "tickers": list(facts.tickers),
            "exchanges": [e or "" for e in facts.exchanges],
            "ticker_exchange_aligned": facts.ticker_exchange_aligned,
            "exchange_listing_status": facts.listing_status.value,
            "legal_domicile_class": facts.domicile_class,
            "incorporation_code_reported": facts.state_of_incorporation_raw,
            "incorporation_description_reported": facts.state_of_incorporation_description,
            "incorporation_jurisdiction": domicile.incorporation_jurisdiction,
            "incorporation_country": domicile.incorporation_country,
            "us_domiciled": domicile.us_domiciled,
            "business_address_reported": facts.business_state_or_country_raw,
            "business_address_description_reported": facts.business_state_or_country_description,
            "business_address_foreign_flag": facts.business_is_foreign_location,
            "business_address_country": domicile.business_address_country,
            "filer_category": facts.filer_category,
            "fiscal_year_end_mmdd": facts.fiscal_year_end_mmdd,
            "sec_reporting_status": facts.reporting_status.value
            if facts.filings_readable
            else "unknown",
            "latest_periodic_filing_date": facts.last_periodic_filing_date,
            "latest_filing_date": facts.latest_filing_date,
            "latest_filing_form": facts.latest_filing_form,
            "recent_filing_count": facts.recent_filing_count if facts.filings_readable else None,
            "older_filing_pages": facts.older_filing_pages,
            "eligibility_tier": decision.tier,
            "business_category": decision.category,
            "review_status": _review_status(decision),
            "decision_basis": decision.basis,
            "decision_source": decision.source,
            "rules_version": decision.rules_version,
            "eligibility_reason_codes": list(decision.reason_codes),
            "suggested_category": decision.suggested,
            "rule_trace": list(decision.trace),
            "run_outcome": candidate.outcome,
            "run_failure": candidate.failure,
            "persisted_in_catalogue": persisted_row,
            "discovery_run_id": outcome.summary.run_id,
            "source_snapshot_sha256": outcome.source_metadata.get("sha256"),
            "source_snapshot_retrieved_at": outcome.source_metadata.get("retrieved_at"),
            "entry_name": candidate.entry_name,
            "entry_sha256": candidate.entry_sha256,
            "source_artifact_id": candidate.artifact_id,
            "last_discovery_timestamp": discovered_at,
            "data_label": data_label,
        }
    )
    if stored is not None:
        row.update(stored)
    issuer_id = issuer_id_for(candidate.cik)
    result = availability_of(issuer_id) if availability_of and persisted_row else None
    row.update(_availability_columns(result))
    return {key: _plain(value) for key, value in row.items()}


def _counter(rows: Sequence[dict[str, Any]], key: str) -> dict[str, int]:
    counts = Counter("" if row[key] is None else str(row[key]) for row in rows)
    return dict(sorted(counts.items()))


def _sic_rows(
    rows: Sequence[dict[str, Any]], outcome: BulkDiscoveryOutcome, rules: EligibilityRules
) -> list[dict[str, Any]]:
    by_sic: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_sic.setdefault(row["sic"] or "none", []).append(row)
    codes = set(by_sic) | set(rules.sic_defaults) | set(rules.hard_exclusions)
    codes |= set(rules.supplemental_sics)
    codes |= {
        sic
        for sic in outcome.tally.by_sic_all
        if sic.isdigit() and rules.sic_from <= int(sic) <= rules.sic_to
    }
    out: list[dict[str, Any]] = []
    totals = Counter[str]()
    for code in sorted(codes, key=lambda c: (not c.isdigit(), c)):
        group = by_sic.get(code, [])
        tiers = Counter(row["eligibility_tier"] for row in group)
        bucket = (
            sic_bucket(
                None if code == "none" else code,
                sic_from=rules.sic_from,
                sic_to=rules.sic_to,
                hard_exclusions=rules.hard_exclusions,
                supplemental=rules.supplemental_sics,
            )
            if code != "invalid"
            else SicBucket.invalid
        )
        archive = outcome.tally.by_sic_all.get(code, 0)
        in_scope = bucket in (
            SicBucket.primary_range,
            SicBucket.hard_excluded,
            SicBucket.supplemental,
        )
        description = outcome.tally.description_of(code) if code.isdigit() else None
        if description is None and group:
            description = group[0]["sic_description"]
        entry = {
            "sic": code,
            "sic_description": description or "",
            "sic_bucket": bucket.value,
            "archive_records": archive,
            "master_rows": len(group),
            "core": tiers["core"],
            "adjacent": tiers["adjacent"],
            "review_required": tiers["review_required"],
            "excluded": tiers["excluded"],
            "not_classified": tiers["not_classified"],
            "persisted": sum(1 for row in group if row["persisted_in_catalogue"]),
            "census_only": sum(
                1 for row in group if row["discovery_scope"] == "census_only_hard_excluded_sic"
            ),
            "reconciles": (
                ("yes" if archive == len(group) else "NO")
                if in_scope
                else "n/a (known or nominated issuers only)"
            ),
        }
        out.append(entry)
        for key in ("archive_records", "master_rows", "core", "adjacent", "review_required"):
            totals[key] += int(entry[key])
        for key in ("excluded", "not_classified", "persisted", "census_only"):
            totals[key] += int(entry[key])
    out.append(
        {
            "sic": "TOTAL",
            "sic_description": "",
            "sic_bucket": "",
            **{key: totals[key] for key in SIC_COLUMNS[3:12]},
            "reconciles": "yes"
            if all(e["reconciles"] != "NO" for e in out)
            else "NO",
        }
    )
    return out


def build_census_catalogue(
    outcome: BulkDiscoveryOutcome,
    *,
    rules: EligibilityRules,
    data_label: str,
    generated_at: datetime,
    repo: CatalogueRepository | None = None,
    availability_of: Callable[[UUID], AvailabilityResult | None] | None = None,
    preflight: AvailabilityBatchSummary | None = None,
) -> CensusCatalogue:
    if data_label not in DATA_LABELS:
        raise ValueError(f"data_label must be one of {sorted(DATA_LABELS)}")
    if outcome.persisted and repo is None:
        raise ValueError("a persisted run is exported from the catalogue repository")
    discovered_at = outcome.summary.finished_at
    rows = sorted(
        (
            _row(
                candidate,
                outcome,
                repo=repo,
                availability_of=availability_of,
                data_label=data_label,
                discovered_at=discovered_at,
            )
            for candidate in (*outcome.candidates, *outcome.census_only)
        ),
        key=lambda row: str(row["cik"]),
    )
    sic_rows = _sic_rows(rows, outcome, rules)
    candidates = [r for r in rows if r["discovery_scope"] == "discovery_candidate"]
    assessed = [r for r in rows if r["availability_status"] == "assessed"]
    summary: dict[str, Any] = {
        "qualification": QUALIFICATION,
        "not_a_claim": NOT_A_CLAIM,
        "data_label": data_label,
        "generated_at": generated_at.isoformat(),
        "generator": {"name": GENERATOR, "version": GENERATOR_VERSION},
        "run": _plain(
            {
                "run_id": outcome.summary.run_id,
                "status": outcome.summary.status,
                "dry_run": outcome.summary.dry_run,
                "persisted": outcome.persisted,
                "rules_version": outcome.summary.rules_version,
                "started_at": outcome.summary.started_at,
                "finished_at": outcome.summary.finished_at,
                "candidate_manifest_artifact_id": outcome.summary.candidate_manifest_artifact_id,
                "candidate_set_sha256": outcome.candidate_set_sha256,
            }
        ),
        "source": _plain(
            {k: v for k, v in outcome.source_metadata.items() if k != "sic_descriptions"}
        ),
        "discovery_config": _plain(outcome.discovery_config),
        "counts": _plain(
            {k: v for k, v in outcome.summary.counts.items() if k != "by_sic_all"}
        ),
        "archive_sic_distribution": _plain(outcome.summary.counts.get("by_sic_all", {})),
        "reconciliation": _plain(list(outcome.reconciliation)),
        "master_catalogue": {
            "rows": len(rows),
            "discovery_candidates": len(candidates),
            "census_only_hard_excluded": len(rows) - len(candidates),
            "persisted": sum(1 for r in rows if r["persisted_in_catalogue"]),
            "by_eligibility_tier": _counter(rows, "eligibility_tier"),
            "candidates_by_eligibility_tier": _counter(candidates, "eligibility_tier"),
            "by_business_category": _counter(rows, "business_category"),
            "by_review_status": _counter(rows, "review_status"),
            "by_discovery_reason": _counter(rows, "discovery_reason"),
            "by_legal_domicile_class": _counter(rows, "legal_domicile_class"),
            "by_us_domiciled": _counter(rows, "us_domiciled"),
            "by_business_address_foreign_flag": _counter(rows, "business_address_foreign_flag"),
            "by_sec_reporting_status": _counter(rows, "sec_reporting_status"),
            "by_exchange_listing_status": _counter(rows, "exchange_listing_status"),
            "review_required_rows": sum(
                1 for r in rows if r["review_status"] in ("review_required", "spot_check")
            ),
            "excluded_rows": sum(1 for r in rows if r["eligibility_tier"] == "excluded"),
        },
        "transitions": dict(outcome.transitions),
        "known_absent_from_archive": list(outcome.known_absent),
        "known_invalid_in_archive": list(outcome.known_invalid),
        "availability": {
            "preflight_batch": _plain(preflight.model_dump()) if preflight else None,
            "assessed": len(assessed),
            "failed": sum(1 for r in rows if r["availability_status"] == "failed"),
            "not_assessed": sum(1 for r in rows if r["availability_status"] == "not_assessed"),
            "by_published_tier": _counter(assessed, "availability_published_tier"),
            "by_companyfacts_status": _counter(assessed, "companyfacts_status"),
            "with_periodic_filing_in_365d": sum(
                1
                for r in assessed
                if (r["tenk_count_365d"] or 0) + (r["tenq_count_365d"] or 0) > 0
            ),
        },
        "limitations": list(LIMITATIONS),
    }
    return CensusCatalogue(rows=tuple(rows), sic_rows=tuple(sic_rows), summary=summary)


LIMITATIONS = (
    (
        "SIC is the discovery index: an issuer whose primary SEC SIC is outside 2800-2899 is "
        "found only as a known issuer, a reviewer nomination (G §4.1) or through supplemental "
        "SICs (none approved; D-06)."
    ),
    "SIC 2833-2836 filers are listed as excluded census rows and never catalogued (HR_SIC_PHARMA).",
    (
        "An in-range SIC is never research-eligible by itself: auto-approval also needs an "
        "'operating' entity type and no review keyword (ADR-0007); everything else is "
        "review_required."
    ),
    (
        "Keyword signals read the conformed name only until Item 1 excerpts are ingested; "
        "business descriptions are not used yet, so borderline issuers stay review_required."
    ),
    (
        "legal_domicile_class 'code_not_in_us_reference' marks an incorporation code outside the "
        "US seed of ref_edgar_location_code; us_domiciled stays empty (D-08) until the SEC foreign "
        "codes are loaded."
    ),
    (
        "sec_reporting_status uses the submissions 'recent' block only; issuers whose older "
        "filings sit in page files may read 'unknown'."
    ),
    "The bulk ZIP is published nightly by SEC; a census is up to about a day stale.",
)


# --- writing ---------------------------------------------------------------------------------


def _csv_value(column: str, value: Any) -> str:
    if value is None:
        return ""
    if column == "former_names":
        return "; ".join(
            f"{item['name']} [{item.get('from') or ''}..{item.get('to') or ''}]" for item in value
        )
    if column == "rule_trace":
        return "; ".join(f"{item.get('rule_id')}={item.get('outcome')}" for item in value)
    if column in _LIST_COLUMNS:
        return ";".join(str(item) for item in value)
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _csv_bytes(rows: Sequence[dict[str, Any]], columns: Sequence[str]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow([_csv_value(column, row.get(column)) for column in columns])
    return buffer.getvalue().encode("utf-8")


def _json_bytes(value: Any) -> bytes:
    return (json.dumps(_plain(value), indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _read_csv_ciks(path: Path) -> list[str]:
    with path.open(encoding="utf-8", newline="") as handle:
        return [row["cik"] for row in csv.DictReader(handle)]


def _consistency(out_dir: Path, catalogue: CensusCatalogue) -> list[dict[str, Any]]:
    """Read the written files back and check that they describe the same rows."""
    master_csv = _read_csv_ciks(out_dir / MASTER_CSV)
    master_json_doc = json.loads((out_dir / MASTER_JSON).read_text(encoding="utf-8"))
    master_json = [row["cik"] for row in master_json_doc["issuers"]]
    review = _read_csv_ciks(out_dir / REVIEW_CSV)
    excluded = _read_csv_ciks(out_dir / EXCLUDED_CSV)
    with (out_dir / SIC_CSV).open(encoding="utf-8", newline="") as handle:
        sic_total = next(r for r in csv.DictReader(handle) if r["sic"] == "TOTAL")
    master_set = set(master_csv)
    rows = catalogue.rows
    checks = [
        ("master CSV and JSON list the same CIKs in the same order", master_csv == master_json),
        ("master CSV has no duplicate CIK", len(master_set) == len(master_csv)),
        ("master JSON issuer_count equals its rows", master_json_doc["issuer_count"] == len(rows)),
        ("master rows equal the canonical dataset", master_csv == [r["cik"] for r in rows]),
        ("review rows are a subset of the master", set(review) <= master_set),
        ("excluded rows are a subset of the master", set(excluded) <= master_set),
        (
            "review rows equal master rows with review_required or spot_check",
            review
            == [r["cik"] for r in rows if r["review_status"] in ("review_required", "spot_check")],
        ),
        (
            "excluded rows equal master rows with tier excluded",
            excluded == [r["cik"] for r in rows if r["eligibility_tier"] == "excluded"],
        ),
        ("SIC reconciliation total equals master rows", int(sic_total["master_rows"]) == len(rows)),
        ("every in-scope SIC reconciles with the archive", sic_total["reconciles"] == "yes"),
        (
            "census reconciliation identities hold",
            all(bool(c["holds"]) for c in catalogue.summary["reconciliation"]),
        ),
    ]
    return [{"check": name, "holds": bool(ok)} for name, ok in checks]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_census_catalogue(catalogue: CensusCatalogue, out_dir: Path) -> dict[str, Any]:
    """Write every output, read them back, then write the manifest; returns the manifest."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rows = catalogue.rows
    label = catalogue.summary["data_label"]
    (out / MASTER_CSV).write_bytes(_csv_bytes(rows, MASTER_COLUMNS))
    (out / MASTER_JSON).write_bytes(
        _json_bytes(
            {
                "data_label": label,
                "qualification": QUALIFICATION,
                "discovery_run_id": catalogue.summary["run"]["run_id"],
                "source_snapshot_sha256": catalogue.summary["source"].get("sha256"),
                "columns": list(MASTER_COLUMNS),
                "issuer_count": len(rows),
                "issuers": list(rows),
            }
        )
    )
    (out / SIC_CSV).write_bytes(_csv_bytes(catalogue.sic_rows, SIC_COLUMNS))
    review = [r for r in rows if r["review_status"] in ("review_required", "spot_check")]
    (out / REVIEW_CSV).write_bytes(_csv_bytes(review, MASTER_COLUMNS))
    excluded = [r for r in rows if r["eligibility_tier"] == "excluded"]
    (out / EXCLUDED_CSV).write_bytes(_csv_bytes(excluded, MASTER_COLUMNS))
    (out / SUMMARY_JSON).write_bytes(_json_bytes(catalogue.summary))
    checks = _consistency(out, catalogue)
    (out / REPORT_MD).write_text(render_report(catalogue, checks), encoding="utf-8")
    row_counts = {
        MASTER_CSV: len(rows),
        MASTER_JSON: len(rows),
        SIC_CSV: len(catalogue.sic_rows),
        REVIEW_CSV: len(review),
        EXCLUDED_CSV: len(excluded),
    }
    files = {
        name: {
            "sha256": _sha256(out / name),
            "bytes": (out / name).stat().st_size,
            "rows": row_counts.get(name),
        }
        for name in (MASTER_CSV, MASTER_JSON, SUMMARY_JSON, SIC_CSV, REVIEW_CSV, EXCLUDED_CSV)
        + (REPORT_MD,)
    }
    master_ciks = "\n".join(str(r["cik"]) for r in rows)
    manifest = {
        "data_label": label,
        "generator": {"name": GENERATOR, "version": GENERATOR_VERSION},
        "generated_at": catalogue.summary["generated_at"],
        "discovery_run_id": catalogue.summary["run"]["run_id"],
        "run_status": catalogue.summary["run"]["status"],
        "source_snapshot_sha256": catalogue.summary["source"].get("sha256"),
        "candidate_set_sha256": catalogue.summary["run"]["candidate_set_sha256"],
        "master_cik_set_sha256": hashlib.sha256(master_ciks.encode()).hexdigest(),
        "files": files,
        "consistency_checks": checks,
        "all_checks_hold": all(c["holds"] for c in checks),
    }
    (out / MANIFEST_JSON).write_bytes(_json_bytes(manifest))
    return manifest


# --- report ----------------------------------------------------------------------------------


def _table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    def cell(value: Any) -> str:
        return str(value).replace("|", "\\|").replace("\n", " ")

    lines = [
        "| " + " | ".join(headers) + " |",
        "|" + "|".join("---" for _ in headers) + "|",
    ]
    lines.extend("| " + " | ".join(cell(v) for v in row) + " |" for row in rows)
    return "\n".join(lines)


def _kv(mapping: Mapping[str, Any]) -> str:
    return _table(("Value", "Count"), [(k or "(empty)", v) for k, v in mapping.items()])


_LABEL_TEXT = {
    "real_sec_data": "REAL SEC DATA — downloaded by CII from SEC through the gated SEC client.",
    "synthetic_test_data": (
        "SYNTHETIC TEST DATA — every CIK, name and filing is invented. This is NOT an SEC census "
        "and proves nothing about the real SEC universe."
    ),
    "local_file_unverified": (
        "LOCAL FILE — a ZIP read from local disk; CII did not observe an SEC response for it, so "
        "its provenance is unverified."
    ),
}


def render_report(catalogue: CensusCatalogue, checks: Sequence[dict[str, Any]]) -> str:
    s = catalogue.summary
    counts = s["counts"]
    master = s["master_catalogue"]
    source = s["source"]
    archive = source.get("archive", {})
    run = s["run"]
    lines = [
        "# SEC chemical universe verification report",
        "",
        f"**Data label: {_LABEL_TEXT[s['data_label']]}**",
        "",
        f"> {QUALIFICATION}",
        ">",
        f"> {NOT_A_CLAIM}",
        "",
        f"Generated {s['generated_at']} by `{GENERATOR}` {GENERATOR_VERSION}.",
        "",
        "## 1. Source snapshot provenance",
        "",
        _table(
            ("Field", "Value"),
            [
                ("Acquisition", source.get("acquisition")),
                ("URL", source.get("url") or "(local file)"),
                ("File name", source.get("file_name") or ""),
                ("Retrieved at", source.get("retrieved_at") or ""),
                ("HTTP status", source.get("http_status") or ""),
                ("Last-Modified", source.get("last_modified") or ""),
                ("ETag", source.get("etag") or ""),
                ("Archive bytes", source.get("byte_size")),
                ("Archive SHA-256", source.get("sha256")),
                ("ZIP entries (declared / read)", (f"{archive.get('declared_entries')} / "
                 f"{archive.get('entries_total')}")),
                ("Entry timestamps (min .. max, as recorded in the ZIP)",
                 f"{archive.get('entry_mtime_min')} .. {archive.get('entry_mtime_max')}"),
                ("Entry naming (A-24)", source.get("entry_naming_a24")),
            ],
        ),
        "",
        "## 2. Discovery run",
        "",
        _table(
            ("Field", "Value"),
            [
                ("Run id", run["run_id"]),
                ("Status", run["status"]),
                ("Dry run", run["dry_run"]),
                ("Persisted to the catalogue", run["persisted"]),
                ("Rules version", run["rules_version"]),
                ("Started / finished", f"{run['started_at']} / {run['finished_at']}"),
                ("Candidate manifest artifact", run["candidate_manifest_artifact_id"] or ""),
                ("Candidate set SHA-256", run["candidate_set_sha256"]),
            ],
        ),
        "",
        "## 3. Archive and record accounting",
        "",
        _table(
            ("Measure", "Count"),
            [
                ("ZIP entries", counts.get("archive_entries_total")),
                ("Main entries (CIK##########.json)", counts.get("archive_main_entries")),
                ("Page entries (never read)", counts.get("archive_page_entries")),
                ("Unexpected entries", counts.get("archive_unexpected_entries")),
                ("Unsafe entry names", counts.get("archive_unsafe_name_entries")),
                ("Duplicate extra main entries", counts.get("archive_duplicate_extra_entries")),
                ("Invalid CIK entries", counts.get("archive_invalid_cik_entries")),
                ("Filer records examined", counts.get("records_examined")),
                ("Valid filer records", counts.get("records_valid")),
                ("Invalid filer records", counts.get("records_invalid")),
                ("Unique valid CIKs", counts.get("unique_valid_ciks")),
                ("Decided by the SIC scan", counts.get("decided_by_scan")),
                ("Decided on parsed JSON", counts.get("decided_by_parse")),
                ("Discovery candidates", counts.get("candidates")),
                ("Hard-excluded SIC filers listed", counts.get("hard_excluded_listed")),
            ],
        ),
        "",
        "SIC buckets of the valid records:",
        "",
        _kv(counts.get("sic_buckets", {})),
        "",
        "Invalid record reasons:",
        "",
        _kv(counts.get("invalid_reasons", {}) or {"none": 0}),
        "",
        "## 4. Reconciliation identities",
        "",
        _table(
            ("Identity", "Left", "Right", "Holds"),
            [(c["identity"], c["left"], c["right"], c["holds"]) for c in s["reconciliation"]],
        ),
        "",
        "Export read-back checks:",
        "",
        _table(("Check", "Holds"), [(c["check"], c["holds"]) for c in checks]),
        "",
        "## 5. Counts by SIC",
        "",
        _table(
            ("SIC", "Description", "Bucket", "Archive", "Master", "Core", "Adjacent", "Review",
             "Excluded", "Reconciles"),
            [
                (r["sic"], r["sic_description"], r["sic_bucket"], r["archive_records"],
                 r["master_rows"], r["core"], r["adjacent"], r["review_required"], r["excluded"],
                 r["reconciles"])
                for r in catalogue.sic_rows
            ],
        ),
        "",
        "## 6. Master catalogue",
        "",
        (f"Rows: {master['rows']} (discovery candidates {master['discovery_candidates']}, "
        f"hard-excluded census rows {master['census_only_hard_excluded']}, persisted "
        f"{master['persisted']}). Review queue rows: {master['review_required_rows']}. "
        f"Excluded rows: {master['excluded_rows']}."),
        "",
        "By eligibility tier (all rows):",
        "",
        _kv(master["by_eligibility_tier"]),
        "",
        "By eligibility tier (discovery candidates only):",
        "",
        _kv(master["candidates_by_eligibility_tier"]),
        "",
        "By legal domicile class:",
        "",
        _kv(master["by_legal_domicile_class"]),
        "",
        "By SEC reporting status:",
        "",
        _kv(master["by_sec_reporting_status"]),
        "",
        "By exchange listing status:",
        "",
        _kv(master["by_exchange_listing_status"]),
        "",
        "By discovery reason:",
        "",
        _kv(master["by_discovery_reason"]),
        "",
        "## 7. Run-over-run transitions",
        "",
        _kv(s["transitions"] or {"(dry run or first run)": 0}),
        "",
        (f"Known issuers absent from the archive: {len(s['known_absent_from_archive'])}; "
        f"known issuers with an unreadable entry: {len(s['known_invalid_in_archive'])}."),
        "",
        "## 8. Filing availability preflight",
        "",
        _table(
            ("Measure", "Value"),
            [
                ("Assessed", s["availability"]["assessed"]),
                ("Failed", s["availability"]["failed"]),
                ("Not assessed", s["availability"]["not_assessed"]),
                ("With a 10-K or 10-Q filed in the trailing 365 days",
                 s["availability"]["with_periodic_filing_in_365d"]),
            ],
        ),
        "",
        "By published availability tier:",
        "",
        _kv(s["availability"]["by_published_tier"] or {"(not assessed)": 0}),
        "",
        "## 9. Known limitations",
        "",
        *[f"* {item}" for item in s["limitations"]],
        "",
    ]
    return "\n".join(lines)


__all__ = [
    "DATA_LABELS",
    "EXCLUDED_CSV",
    "MANIFEST_JSON",
    "MASTER_COLUMNS",
    "MASTER_CSV",
    "MASTER_JSON",
    "NOT_A_CLAIM",
    "QUALIFICATION",
    "REPORT_MD",
    "REVIEW_CSV",
    "SIC_COLUMNS",
    "SIC_CSV",
    "SUMMARY_JSON",
    "CensusCatalogue",
    "build_census_catalogue",
    "render_report",
    "write_census_catalogue",
]
