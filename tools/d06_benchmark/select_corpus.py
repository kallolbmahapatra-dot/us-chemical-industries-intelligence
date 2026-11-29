"""Select the benchmark corpus: the 18 filings indexed in production (c2_v1_e1) plus approved
core/adjacent issuers from ``config/classification_reviews.v1.csv`` with a latest-10-K URL.

Writes ``corpus_selection.json`` (evidence directory). Filing metadata (accession, form, report and
filing dates, primary document, conformed name) is read from SEC's submissions API."""

from __future__ import annotations

import csv
import json
import re
import sys

from common import EVIDENCE, REPO, sec_get, write_json

EXTRA = int(sys.argv[1]) if len(sys.argv) > 1 else 24


def submissions(cik: str) -> dict:
    return json.loads(sec_get(f"https://data.sec.gov/submissions/CIK{cik}.json"))


def filing_meta(cik: str, accession: str) -> dict:
    sub = submissions(cik)
    recent = sub["filings"]["recent"]
    for i, acc in enumerate(recent["accessionNumber"]):
        if acc == accession:
            return {
                "cik": cik,
                "name": sub["name"],
                "accession": acc,
                "form": recent["form"][i],
                "report_date": recent["reportDate"][i],
                "filing_date": recent["filingDate"][i],
                "primary_document": recent["primaryDocument"][i],
                "fiscal_year_end": sub.get("fiscalYearEnd"),
            }
    raise LookupError(f"{cik} {accession} not in recent submissions")


def main() -> None:
    snapshot = json.loads(
        (REPO / "docs/verification/closure_20261129/production_snapshot.json").read_text(encoding="utf-8")
    )
    selected = []
    for filing in snapshot["indexed_filings"]:
        meta = filing_meta(filing["cik"], filing["accession_number"])
        meta["group"] = "production_c2_v1_e1"
        selected.append(meta)
    production = {m["cik"] for m in selected}
    rows = list(csv.DictReader((REPO / "config/classification_reviews.v1.csv").open(encoding="utf-8")))
    extra = []
    for row in rows:
        if row["decision_classification"] not in ("core", "adjacent") or not row["latest_10k_url"]:
            continue
        cik = row["cik"].zfill(10)
        if cik in production:
            continue
        match = re.search(r"/Archives/edgar/data/\d+/(\d{10})(\d{2})(\d{6})/", row["latest_10k_url"])
        if not match:
            continue
        accession = f"{match.group(1)}-{match.group(2)}-{match.group(3)}"
        try:
            meta = filing_meta(cik, accession)
        except LookupError:
            continue
        if not meta["form"].startswith("10-K"):
            continue
        meta["group"] = "approved_universe"
        meta["classification"] = row["decision_classification"]
        meta["business_category"] = row["decision_business_category"]
        extra.append(meta)
    # deterministic spread: every k-th of the CIK-ordered list
    extra.sort(key=lambda m: m["cik"])
    step = max(1, len(extra) // EXTRA)
    chosen = extra[::step][:EXTRA]
    selected.extend(chosen)
    write_json(EVIDENCE / "corpus_selection.json", {"filings": selected, "approved_candidates": len(extra)})
    print(json.dumps({"production": len(production), "extra": len(chosen), "candidates": len(extra)}))


if __name__ == "__main__":
    main()
