"""Pre-registered held-out confirmation bindings (written before any dev dense/hybrid result).

Eleven held-out CORE cases (never the 20 supplemental cases) are bound to filings of the 24
approved-universe issuers -- a different filing set from the dev bindings, which use the 18
production filings. Labels follow the same structural silver protocol as the dev subset
(``lexical_eval.py``): gold = canonical chunks of the bound filing under the filing's own
subsection headings for the asked topic, within the listed 10-K items. Disclosure: these cases
are exposed by this run and must be reported as such. Writes ``heldout_annotations.json``."""

from __future__ import annotations

import json

from common import CACHE, EVIDENCE, REPO, write_json
from lexical_eval import gold_for

RULES = {
    "CII-US-004": {"items": ["10K.ITEM_1", "10K.ITEM_1A", "10K.ITEM_7"], "heading": r"raw material|feedstock|energy"},
    "CII-US-005": {"items": ["10K.ITEM_1", "10K.ITEM_2"], "heading": r"propert|facilit|manufactur|plant|capacity"},
    "CII-US-006": {"items": ["10K.ITEM_1"], "heading": r"compet|customer"},
    "CII-US-011": {"items": ["10K.ITEM_1", "10K.ITEM_7"], "heading": r"research|development|innovation|technolog"},
    "CII-US-016": {"items": ["10K.ITEM_1", "10K.ITEM_1A"], "heading": r"raw material|supplier|supply"},
    "CII-US-049": {"items": ["10K.ITEM_1A", "10K.ITEM_3", "10K.ITEM_8"], "heading": r"legal|litigation|contingenc|environment"},
    "CII-US-050": {"items": ["10K.ITEM_1", "10K.ITEM_1A"], "heading": r"regulat|stewardship|chemical control|reach|tsca"},
    "CII-US-051": {"items": None, "heading": r"pfas|perfluoro"},
    "CII-US-055": {"items": ["10K.ITEM_1A", "10K.ITEM_1C", "10K.ITEM_7A"], "heading": r"cyber|geopolit|foreign|currency"},
    "CII-US-043": {"items": None, "heading": r"environment|remediation"},
    "CII-US-061": {"items": ["10K.ITEM_7", "10K.ITEM_8"], "heading": r"restructur|cost reduction|cost-reduction|productivity"},
}
ISSUER_COUNT = {"CII-US-043": 2, "CII-US-061": 4}
BINDINGS = {"CII-US-043": 1, "CII-US-061": 1}
DEFAULT_BINDINGS = 2


def main() -> None:
    errata = json.loads((REPO / "docs/evaluation/evaluation_errata.v1.0.2.json").read_text(encoding="utf-8"))
    dev = set(errata["dev_subset"])
    supplemental = {c.get("case_id") for c in errata.get("supplemental_cases", [])}
    base = {q["id"]: q["query"] for q in json.loads((REPO / "docs/evaluation/evaluation_dataset.json").read_text(encoding="utf-8"))["queries"]}
    chunks = [json.loads(l) for l in (CACHE / "chunks.jsonl").open(encoding="utf-8")]
    by_acc: dict[str, list[dict]] = {}
    for c in chunks:
        by_acc.setdefault(c["accession"], []).append(c)
    pool = sorted({c["accession"] for c in chunks if c["group"] == "approved_universe"})
    instances = []
    for case_id, rule in RULES.items():
        assert case_id not in dev and case_id not in supplemental and case_id in base, case_id
        eligible = [a for a in pool if gold_for(by_acc[a], rule)]
        n = ISSUER_COUNT.get(case_id, 1)
        groups = [eligible[i : i + n] for i in range(0, len(eligible), n)]
        groups = [g for g in groups if len(g) == n][: BINDINGS.get(case_id, DEFAULT_BINDINGS)]
        for group in groups:
            gold = [cid for a in group for cid in gold_for(by_acc[a], rule)]
            instances.append({"case_id": case_id, "query": base[case_id], "accessions": group,
                              "ciks": [by_acc[a][0]["cik"] for a in group], "gold_chunk_ids": gold})
    write_json(EVIDENCE / "heldout_annotations.json", {
        "partition": "held-out core (exposed by this confirmation run)", "label_type": "silver, structural (heading_path rule), model-defined",
        "rules": RULES, "instances": instances,
    })
    print(json.dumps({"instances": len(instances), "cases": len({i["case_id"] for i in instances})}))


if __name__ == "__main__":
    main()
