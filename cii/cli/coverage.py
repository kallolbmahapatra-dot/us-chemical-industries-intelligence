"""Corpus coverage report: which companies, filings and periods the catalogue represents (Fix 1).

``python -m cii.cli.coverage --database-url URL --out-dir DIR`` writes ``coverage.json`` and
``coverage.md``. Every figure is a SELECT over the ``cii`` schema in a READ ONLY transaction; the
report never writes, never calls SEC and never estimates. The company funnel uses the same rules as
the API and the dashboard (glossary §7):

* discovered: issuers the catalogue holds (SEC census or seed discovery);
* active operating: ``sec_reporting_status = active`` and ``entity_type = operating``;
* eligible: core or adjacent, SEC-active, availability tier A or B (``selectable``);
* ingested: eligible with at least one filing fetched and parsed;
* searchable: eligible with at least one filing in the serving index (``research_readiness = indexed``).

Distinct companies: two catalogued issuers that file the *same* 10-K accession are co-registrants of
one combined report (e.g. Dow Inc. and The Dow Chemical Company) and count once. Other parent and
subsidiary pairs count once only when ``config/issuer_relationships.v1.csv`` records the relationship
with a quote from the subsidiary's own 10-K. Nothing is inferred from names.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cii.contracts.completeness import completeness_of

Row = Mapping[str, Any]
Query = Callable[[str, Mapping[str, Any]], Sequence[Row]]

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
RELATIONSHIPS_FILE = REPOSITORY_ROOT / "config" / "issuer_relationships.v1.csv"
_TIERS = ("A", "B")
_PUBLIC = ("core", "adjacent")

_CATALOGUE_SQL = """
SELECT v.issuer_id, v.cik, v.current_name, v.classification, v.business_category, v.us_domiciled,
       v.incorporation_jurisdiction, v.sec_reporting_status, v.published_tier, v.tickers,
       v.latest_tracked_filing_date, v.tenk_count, v.tenq_count, v.research_readiness,
       v.indexed_filing_count, v.active_fact_count, v.failure_reasons,
       i.entity_type, i.current_sic, i.current_sic_description, i.discovery_presence,
       i.last_periodic_filing_date
FROM cii.v_catalogue v JOIN cii.issuer i USING (issuer_id)
"""
_ISSUER_SQL = """
SELECT issuer_id, cik, current_name, entity_type, sec_reporting_status, classification, us_domiciled,
       discovery_presence
FROM cii.issuer
"""
_DECISION_SQL = """
SELECT i.issuer_id, d.decision_basis, d.reason_codes, d.decided_by
FROM cii.issuer i JOIN cii.issuer_eligibility_decision d ON d.decision_id = i.current_decision_id
"""
_FILING_SQL = """
SELECT f.filing_id, f.accession_number, f.form, f.form_family, f.is_amendment, f.filing_date,
       f.report_date, f.fetch_status, f.parse_status, f.index_status, f.last_error_code,
       f.quarantined_at IS NOT NULL AS quarantined, fi.issuer_id, fi.header_filer_ordinal
FROM cii.filing f JOIN cii.filing_issuer fi USING (filing_id)
"""
_SERVING_SQL = """
SELECT index_id, chunker_id FROM cii.index_manifest WHERE is_serving_active ORDER BY created_at DESC LIMIT 1
"""
_CHUNK_SQL = """
SELECT c.filing_id, e.status, e.error_code
FROM cii.document_chunk c
LEFT JOIN cii.chunk_index_entry e ON e.chunk_id = c.chunk_id AND e.index_id = :index_id
WHERE c.chunker_id = :chunker_id AND c.status = 'active'
"""


@dataclass(frozen=True)
class Relationship:
    subject_cik: str
    object_cik: str
    relationship_type: str
    evidence_url: str
    evidence_quote: str


def load_relationships(path: Path = RELATIONSHIPS_FILE) -> list[Relationship]:
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return [
            Relationship(
                subject_cik=row["subject_cik"].strip().zfill(10),
                object_cik=row["object_cik"].strip().zfill(10),
                relationship_type=row["relationship_type"].strip(),
                evidence_url=row["evidence_url"].strip(),
                evidence_quote=row["evidence_quote"].strip(),
            )
            for row in csv.DictReader(handle)
            if (row.get("subject_cik") or "").strip()
        ]


def _is_eligible(row: Row) -> bool:
    return (
        row["classification"] in _PUBLIC
        and row["sec_reporting_status"] == "active"
        and row["published_tier"] in _TIERS
    )


def _domicile(value: bool | None) -> str:
    return "us" if value is True else "foreign" if value is False else "undetermined"


def _count(rows: Iterable[Row], *keys: str) -> dict[str, int]:
    counter = Counter("/".join(str(r[k]) for k in keys) for r in rows)
    return dict(sorted(counter.items(), key=lambda item: (-item[1], item[0])))


def _exclusion_reason(decision: Row | None) -> str:
    if decision is None:
        return "no_decision"
    if decision["decision_basis"] == "manual":
        return "manual_review"
    return "+".join(decision["reason_codes"] or []) or str(decision["decision_basis"])


def _distinct(
    eligible: Sequence[Row], filings: Sequence[Row], relationships: Sequence[Relationship]
) -> tuple[dict[Any, Any], list[dict[str, str]]]:
    """Each eligible issuer's company (the issuer that represents it), and why two are one company."""
    by_id = {r["issuer_id"]: r for r in eligible}
    by_cik = {r["cik"]: r for r in eligible}
    # union-find over eligible issuers
    parent = {issuer_id: issuer_id for issuer_id in by_id}

    def find(x: Any) -> Any:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(keep: Any, fold: Any) -> None:
        parent[find(fold)] = find(keep)

    duplicates: list[dict[str, str]] = []
    filers: dict[str, dict[Any, int]] = defaultdict(dict)  # accession -> issuer -> header filer ordinal
    dates: dict[str, Any] = {}
    for f in filings:
        if f["form_family"] == "10-K" and f["issuer_id"] in by_id:
            filers[f["accession_number"]][f["issuer_id"]] = f.get("header_filer_ordinal") or 99
            dates[f["accession_number"]] = f["filing_date"]
    for accession in sorted(filers, key=lambda a: (dates[a], a), reverse=True):  # latest combined 10-K first
        ordinals = filers[accession]
        if len(ordinals) < 2:
            continue
        # the first filer named in the combined report's SEC header represents the company
        keep, *others = sorted(ordinals, key=lambda i: (ordinals[i], by_id[i]["cik"]))
        for other in others:
            if find(other) == find(keep):
                continue
            union(keep, other)
            duplicates.append(
                {
                    "cik": by_id[other]["cik"],
                    "name": by_id[other]["current_name"],
                    "same_company_as": by_id[keep]["current_name"],
                    "basis": "co_registrant",
                    "evidence": f"files the same 10-K ({accession}, filed {dates[accession]})",
                }
            )
    for rel in relationships:
        subject, obj = by_cik.get(rel.subject_cik), by_cik.get(rel.object_cik)
        if subject is None or obj is None or find(subject["issuer_id"]) == find(obj["issuer_id"]):
            continue
        union(obj["issuer_id"], subject["issuer_id"])
        duplicates.append(
            {
                "cik": subject["cik"],
                "name": subject["current_name"],
                "same_company_as": obj["current_name"],
                "basis": rel.relationship_type,
                "evidence": f'"{rel.evidence_quote}" ({rel.evidence_url})',
            }
        )
    return {issuer_id: find(issuer_id) for issuer_id in by_id}, duplicates


def _discovery_source(row: Row) -> str:
    """How the issuer entered the catalogue: nominated, a supplemental SIC, or the chemical SIC range."""
    if row.get("discovery_presence") == "nominated":
        return "nominated"
    sic = str(row.get("current_sic") or "")
    return "sic_2800_2899" if sic[:2] == "28" else "supplemental_sic"


def build_report(query: Query, *, relationships: Sequence[Relationship] = ()) -> dict[str, Any]:
    catalogue = query(_CATALOGUE_SQL, {})
    issuers = query(_ISSUER_SQL, {})
    decisions = {r["issuer_id"]: r for r in query(_DECISION_SQL, {})}
    filings = query(_FILING_SQL, {})
    serving = query(_SERVING_SQL, {})
    by_issuer: dict[Any, list[Row]] = defaultdict(list)
    for f in filings:
        by_issuer[f["issuer_id"]].append(f)

    active_operating = [
        r for r in issuers if r["sec_reporting_status"] == "active" and (r["entity_type"] or "operating") == "operating"
    ]
    eligible = [r for r in catalogue if _is_eligible(r)]
    eligible_ids = {r["issuer_id"] for r in eligible}
    parsed = {f["issuer_id"] for f in filings if f["parse_status"] == "succeeded"}
    searchable = [r for r in eligible if r["research_readiness"] == "indexed"]
    company_of, duplicates = _distinct(eligible, filings, relationships)
    distinct = len(set(company_of.values()))
    by_issuer_id = {r["issuer_id"]: r for r in eligible}
    representatives = [by_issuer_id[issuer_id] for issuer_id in sorted(set(company_of.values()), key=str)]
    searchable_ids = {r["issuer_id"] for r in searchable}
    distinct_ingested = len({company_of[i] for i in eligible_ids & parsed})
    distinct_searchable = len({company_of[i] for i in searchable_ids})
    eligible_us = [r for r in eligible if r["us_domiciled"] is True]

    # completeness of every ingested filing in the serving index
    completeness: dict[Any, Any] = {}
    index_id = None
    if serving:
        index_id, chunker_id = serving[0]["index_id"], serving[0]["chunker_id"]
        per_filing: dict[Any, list[tuple[str, str | None]]] = defaultdict(list)
        totals: Counter[Any] = Counter()
        for row in query(_CHUNK_SQL, {"index_id": index_id, "chunker_id": chunker_id}):
            totals[row["filing_id"]] += 1
            if row["status"] is not None:
                per_filing[row["filing_id"]].append((row["status"], row["error_code"]))
        for filing_id, total in totals.items():
            completeness[filing_id] = completeness_of(index_id, total, per_filing.get(filing_id, []))

    unique_filings = {f["filing_id"]: f for f in filings}
    eligible_filings = {f["filing_id"]: f for f in filings if f["issuer_id"] in eligible_ids}
    ingested_filings = [f for f in eligible_filings.values() if f["parse_status"] == "succeeded"]
    states = Counter(
        completeness[f["filing_id"]].state if f["filing_id"] in completeness else "not_started"
        for f in ingested_filings
    )
    periods: dict[str, dict[str, Any]] = {}
    for form in sorted({f["form_family"] for f in ingested_filings}):
        subset = [f for f in ingested_filings if f["form_family"] == form]
        reports = sorted(f["report_date"] for f in subset if f["report_date"])
        periods[form] = {
            "filings": len(subset),
            "issuers": len({f["issuer_id"] for f in subset}),
            "earliest_period_end": reports[0].isoformat() if reports else None,
            "latest_period_end": reports[-1].isoformat() if reports else None,
            "period_end_years": dict(sorted(Counter(str(d.year) for d in reports).items())),
        }

    exclusions = {
        "not_active": _count(
            (r for r in issuers if r["sec_reporting_status"] != "active"), "sec_reporting_status"
        ),
        "not_operating_entity": sum(
            1 for r in issuers if r["sec_reporting_status"] == "active" and (r["entity_type"] or "operating") != "operating"
        ),
        "excluded_classification_active_operating": _count(
            ({"reason": _exclusion_reason(decisions.get(r["issuer_id"]))} for r in active_operating if r["classification"] == "excluded"),
            "reason",
        ),
        "review_required_active_operating": sum(1 for r in active_operating if r["classification"] == "review_required"),
        "core_adjacent_not_tier_ab": _count(
            (
                r for r in catalogue
                if r["classification"] in _PUBLIC and r["sec_reporting_status"] == "active" and r["published_tier"] not in _TIERS
            ),
            "published_tier",
        ),
    }
    failures = {
        "filings_with_error": _count(
            (f for f in eligible_filings.values() if f["last_error_code"]), "last_error_code"
        ),
        "quarantined_filings": sum(1 for f in eligible_filings.values() if f["quarantined"]),
        "availability_failure_reasons": dict(
            Counter(reason for r in catalogue if r["classification"] in _PUBLIC for reason in (r["failure_reasons"] or []))
        ),
    }

    companies = []
    for r in sorted(catalogue, key=lambda r: (r["current_name"] or "").lower()):
        if r["classification"] not in (*_PUBLIC, "review_required") or r["sec_reporting_status"] != "active":
            continue
        own = by_issuer.get(r["issuer_id"], [])
        ingested_own = [f for f in own if f["parse_status"] == "succeeded"]
        own_states = Counter(
            completeness[f["filing_id"]].state if f["filing_id"] in completeness else "not_started"
            for f in ingested_own
        )
        tenks = sorted((f for f in own if f["form_family"] == "10-K" and not f["is_amendment"]), key=lambda f: f["filing_date"])
        decision = decisions.get(r["issuer_id"], {})
        companies.append(
            {
                "cik": r["cik"],
                "name": r["current_name"],
                "tickers": list(r["tickers"] or []),
                "sic": r["current_sic"],
                "discovery_source": _discovery_source(r),
                "same_company_as": (
                    by_issuer_id[company_of[r["issuer_id"]]]["current_name"]
                    if r["issuer_id"] in company_of and company_of[r["issuer_id"]] != r["issuer_id"]
                    else None
                ),
                "classification": r["classification"],
                "business_category": r["business_category"],
                "decision_basis": decision.get("decision_basis"),
                "tier": r["published_tier"],
                "domicile": _domicile(r["us_domiciled"]),
                "jurisdiction": r["incorporation_jurisdiction"],
                "eligible": r["issuer_id"] in eligible_ids,
                "latest_10k": tenks[-1]["filing_date"].isoformat() if tenks else None,
                "filings_tracked": len(own),
                "filings_ingested": len(ingested_own),
                "filings_indexed": r["indexed_filing_count"],
                "index_states": dict(own_states),
                "searchable": r["issuer_id"] in eligible_ids and r["research_readiness"] == "indexed",
                "facts": r["active_fact_count"],
            }
        )

    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "serving_index": index_id,
        "census": {
            "issuers_discovered": len(issuers),
            "by_reporting_status": _count(issuers, "sec_reporting_status"),
            "by_entity_type": _count(issuers, "entity_type"),
        },
        "active_operating": {
            "issuers": len(active_operating),
            "by_classification": _count(active_operating, "classification"),
            "by_domicile": dict(Counter(_domicile(r["us_domiciled"]) for r in active_operating)),
        },
        "funnel": {
            "discovered": len(issuers),
            "active_operating": len(active_operating),
            "core_or_adjacent_active": sum(1 for r in catalogue if r["classification"] in _PUBLIC and r["sec_reporting_status"] == "active"),
            "eligible": len(eligible),
            "eligible_by_classification": _count(eligible, "classification"),
            "eligible_by_tier": _count(eligible, "published_tier"),
            "eligible_by_domicile": dict(Counter(_domicile(r["us_domiciled"]) for r in eligible)),
            "eligible_us_domiciled": len(eligible_us),
            "ingested": len(eligible_ids & parsed),
            "searchable": len(searchable),
            "distinct_eligible_companies": distinct,
            # a company is represented by one issuer (the first filer of a combined report, or the parent)
            "distinct_by_classification": _count(representatives, "classification"),
            "distinct_ingested_companies": distinct_ingested,
            "distinct_searchable_companies": distinct_searchable,
            "eligible_by_business_category": _count(eligible, "classification", "business_category"),
            "eligible_by_discovery_source": dict(Counter(_discovery_source(r) for r in eligible)),
        },
        "same_company": duplicates,
        "filings": {
            "tracked_all_issuers": len(unique_filings),
            "tracked_eligible": len(eligible_filings),
            "tracked_eligible_by_form": _count(eligible_filings.values(), "form_family"),
            "ingested_eligible": len(ingested_filings),
            "index_states_of_ingested": dict(states),
            "reporting_periods_ingested": periods,
        },
        "exclusions": exclusions,
        "failures": failures,
        "companies": companies,
    }


def render_markdown(report: Mapping[str, Any], *, title: str = "CII corpus coverage") -> str:
    f, fl = report["funnel"], report["filings"]
    lines = [
        f"# {title}",
        "",
        (f"Generated {report['generated_at']}; serving index `{report['serving_index'] or 'none'}`. "
        "Read-only SELECTs over the catalogue database; nothing is estimated."),
        "",
        "## Company funnel",
        "",
        "| Step | Companies | Rule |",
        "|---|---:|---|",
        f"| Discovered | {f['discovered']} | issuers in the catalogue (SEC census of the discovery SICs, nominations or seed) |",
        f"| Active operating | {f['active_operating']} | SEC-active periodic filer, entity type operating |",
        f"| Core or adjacent, active | {f['core_or_adjacent_active']} | eligibility classification |",
        f"| **Eligible** | **{f['eligible']}** | core/adjacent, active, availability tier A or B |",
        f"| Eligible, US-domiciled | {f['eligible_us_domiciled']} | incorporated in a US state or DC |",
        f"| **Ingested** | **{f['ingested']}** | eligible, at least one filing parsed |",
        f"| **Searchable** | **{f['searchable']}** | eligible, at least one filing in the serving index |",
        f"| **Distinct eligible companies** | **{f['distinct_eligible_companies']}** | co-registrants and evidenced subsidiaries counted once |",
        f"| Distinct companies, ingested | {f['distinct_ingested_companies']} | of the distinct eligible companies |",
        f"| Distinct companies, searchable | {f['distinct_searchable_companies']} | of the distinct eligible companies |",
        "",
        (f"Eligible issuers by classification: {f['eligible_by_classification']}; distinct companies by classification: "
        f"{f['distinct_by_classification']}; by tier: {f['eligible_by_tier']}; by domicile: {f['eligible_by_domicile']}; "
        f"by discovery source: {f['eligible_by_discovery_source']}."),
        "",
        "| Classification / business category | Eligible issuers |",
        "|---|---:|",
        *[f"| {key.replace('/', ' / ')} | {count} |" for key, count in f["eligible_by_business_category"].items()],
        "",
    ]
    if report["same_company"]:
        lines += ["### Same company, counted once", "", "| CIK | Issuer | Same company as | Basis | Evidence |", "|---|---|---|---|---|"]
        lines += [
            f"| {d['cik']} | {d['name']} | {d['same_company_as']} | {d['basis']} | {d['evidence']} |"
            for d in report["same_company"]
        ]
        lines.append("")
    lines += [
        "## Census",
        "",
        (f"Issuers discovered: {report['census']['issuers_discovered']}. By SEC reporting status: "
        f"{report['census']['by_reporting_status']}. By entity type: {report['census']['by_entity_type']}."),
        "",
        (f"Active operating issuers by classification: {report['active_operating']['by_classification']}; "
        f"by domicile: {report['active_operating']['by_domicile']}."),
        "",
        "## Filings",
        "",
        (f"Tracked filings (all issuers): {fl['tracked_all_issuers']}; of eligible issuers: {fl['tracked_eligible']} "
        f"({fl['tracked_eligible_by_form']}). Ingested (parsed) filings of eligible issuers: {fl['ingested_eligible']}. "
        f"Serving-index state of those ingested filings: {fl['index_states_of_ingested']}."),
        "",
        "| Form | Ingested filings | Issuers | Earliest period end | Latest period end | Period-end years |",
        "|---|---:|---:|---|---|---|",
    ]
    for form, p in fl["reporting_periods_ingested"].items():
        lines.append(
            f"| {form} | {p['filings']} | {p['issuers']} | {p['earliest_period_end']} | {p['latest_period_end']} | {p['period_end_years']} |"
        )
    ex, fa = report["exclusions"], report["failures"]
    lines += [
        "",
        "## Exclusions",
        "",
        f"* Not SEC-active: {ex['not_active']}",
        f"* Active but not an operating entity: {ex['not_operating_entity']}",
        f"* Active operating, classified excluded: {ex['excluded_classification_active_operating']}",
        f"* Active operating, awaiting classification review: {ex['review_required_active_operating']}",
        f"* Core/adjacent and active but not tier A/B: {ex['core_adjacent_not_tier_ab']}",
        "",
        "## Failures",
        "",
        f"* Filings of eligible issuers with an error code: {fa['filings_with_error'] or 'none'}",
        f"* Quarantined filings: {fa['quarantined_filings']}",
        f"* Availability failure reasons (core/adjacent issuers): {fa['availability_failure_reasons'] or 'none'}",
        "",
        "## Companies (SEC-active; core, adjacent and review-required)",
        "",
        "| CIK | Company | Tickers | SIC | Found by | Classification | Category | Basis | Tier | Domicile | Eligible | Latest 10-K | Ingested | Indexed | Searchable | Same company as |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---:|---:|---|---|",
    ]
    for c in report["companies"]:
        lines.append(
            f"| {c['cik']} | {c['name']} | {', '.join(c['tickers'])} | {c['sic']} | {c['discovery_source']} | {c['classification']} | "
            f"{c['business_category']} | {c['decision_basis'] or ''} | {c['tier'] or ''} | {c['domicile']} | "
            f"{'yes' if c['eligible'] else 'no'} | {c['latest_10k'] or ''} | {c['filings_ingested']} | {c['filings_indexed']} | "
            f"{'yes' if c['searchable'] else 'no'} | {c['same_company_as'] or ''} |"
        )
    lines.append("")
    return "\n".join(lines)


def sqlalchemy_query(url: str) -> tuple[Query, Callable[[], None]]:
    """A query function over one READ ONLY transaction (PostgreSQL refuses any write in it)."""
    from sqlalchemy import create_engine, text

    engine = create_engine(url)
    connection = engine.connect()
    connection.exec_driver_sql("SET TRANSACTION READ ONLY")

    def run(sql: str, params: Mapping[str, Any]) -> list[Row]:
        return [dict(row._mapping) for row in connection.execute(text(sql), dict(params))]

    def close() -> None:
        connection.rollback()
        connection.close()
        engine.dispose()

    return run, close


def _json_default(value: object) -> str:
    return str(value)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--database-url", required=True, help="SQLAlchemy URL of the catalogue database")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--title", default="CII corpus coverage")
    parser.add_argument("--relationships", type=Path, default=RELATIONSHIPS_FILE)
    args = parser.parse_args(argv)
    run, close = sqlalchemy_query(args.database_url)
    try:
        report = build_report(run, relationships=load_relationships(args.relationships))
    finally:
        close()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "coverage.json").write_text(json.dumps(report, indent=1, default=_json_default) + "\n", encoding="utf-8")
    (args.out_dir / "coverage.md").write_text(render_markdown(report, title=args.title), encoding="utf-8")
    f = report["funnel"]
    print(
        f"discovered={f['discovered']} active_operating={f['active_operating']} eligible={f['eligible']} "
        f"ingested={f['ingested']} searchable={f['searchable']} distinct={f['distinct_eligible_companies']}",
        file=sys.stdout,
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
