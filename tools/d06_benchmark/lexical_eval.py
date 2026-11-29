"""BM25 (lexical-only) retrieval on the benchmark corpus, local Qdrant 1.20.2, production query body.

Dev partition only for anything that informs a choice (errata v1.0.2 ``dev_subset``). Labels are
SILVER and structural: for each dev narrative case a rule, fixed before any retrieval run and
recorded in ``dev_annotations.json``, marks as gold the canonical chunks of the bound filing that
sit under the filing's own subsection headings for the asked topic (``heading_path``) within the
pre-registered 10-K items. They are model-defined labels, not owner-verified golds, and they are
not verbatim answer spans (ERR-04 spans were not annotated: see the decision record).

Acceptance only (no tuning): the 61 verified filing-text citations of the 15-question live
regression set; a citation counts as retrieved when a top-k chunk of the cited accession contains
its excerpt (whitespace-insensitive; table rows compared without the ``|`` separators).

Usage: ``python lexical_eval.py``. Writes ``dev_annotations.json``, ``lexical_results.json``."""

from __future__ import annotations

import json
import math
import re

from common import CACHE, EVIDENCE, REPO, write_json
from qdrant_bench import call, create, payload, placeholder, upsert

from cii.contracts.ids import issuer_id_for

COLLECTION = "d06bench_lexical"
KS = (5, 8, 10, 20, 40, 100)

# Pre-registered structural rules (dev cases only). heading regex is applied to the chunk's
# heading_path joined with " / " and the section title; items restrict the 10-K items.
RULES = {
    "CII-US-001": {"items": ["10K.ITEM_1"], "heading": r"product|market|segment|business overview|our business|general"},
    "CII-US-002": {"items": ["10K.ITEM_1", "10K.ITEM_8"], "heading": r"segment"},
    "CII-US-013": {"items": ["10K.ITEM_7", "10K.ITEM_8"], "heading": r"segment"},
    "CII-US-037": {"items": ["10K.ITEM_1", "10K.ITEM_7", "10K.ITEM_8"], "heading": r"segment"},
    "CII-US-046": {"items": None, "heading": r"environment|remediation"},
    "CII-US-047": {"items": None, "heading": r"climate|greenhouse|sustainab"},
    "CII-US-057": {"items": None, "heading": r"raw material|energy|feedstock|natural gas"},
}
ISSUER_COUNT = {"CII-US-037": 2, "CII-US-057": 4}
BINDINGS_PER_CASE = 3


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("|", " ")).strip().lower()


def gold_for(chunks: list[dict], rule: dict) -> list[str]:
    pattern = re.compile(rule["heading"], re.IGNORECASE)
    out = []
    for c in chunks:
        if rule["items"] is not None and c["section_code"] not in rule["items"]:
            continue
        heading = " / ".join(c.get("heading_path") or []) + " / " + (c.get("section_title") or "")
        if pattern.search(heading):
            out.append(c["chunk_id"])
    return out


def bm25(query: str, ciks: list[str], limit: int) -> list[str]:
    body = {
        "query": {"text": {"query": query, "scoring": {"bm25": {"k": 1.2, "b": 0.75}}}},
        "using": "lexical_text",
        "filter": {"must": [{"key": "issuer_ids", "match": {"any": [str(issuer_id_for(c)) for c in ciks]}},
                            {"key": "doc_status", "match": {"value": "active"}}]},
        "limit": limit,
        "with_payload": False,
    }
    return [str(p["id"]) for p in call("POST", f"/collections/{COLLECTION}/points/query", body)["result"]["points"]]


def metrics(ranked: list[str], gold: set[str]) -> dict:
    out = {}
    for k in KS:
        top = ranked[:k]
        hits = sum(1 for c in top if c in gold)
        out[f"hit@{k}"] = int(hits > 0)
        out[f"recall@{k}"] = hits / min(len(gold), k) if gold else 0.0
        out[f"precision@{k}"] = hits / k
    first = next((i for i, c in enumerate(ranked[:10]) if c in gold), None)
    out["mrr@10"] = 0.0 if first is None else 1.0 / (first + 1)
    dcg = sum(1.0 / math.log2(i + 2) for i, c in enumerate(ranked[:10]) if c in gold)
    idcg = sum(1.0 / math.log2(i + 2) for i in range(min(10, len(gold))))
    out["ndcg@10"] = dcg / idcg if idcg else 0.0
    return out


def mean(rows: list[dict]) -> dict:
    keys = rows[0].keys()
    return {k: round(sum(r[k] for r in rows) / len(rows), 4) for k in keys}


def main() -> None:
    chunks = [json.loads(l) for l in (CACHE / "chunks.jsonl").open(encoding="utf-8")]
    by_acc: dict[str, list[dict]] = {}
    for c in chunks:
        by_acc.setdefault(c["accession"], []).append(c)
    create(COLLECTION, multivector=False, lexical=True)
    upsert(COLLECTION, [{"id": c["chunk_id"], "vector": {"dense": placeholder(c["chunk_id"], 1)[0]}, "payload": payload(c)} for c in chunks])
    base = json.loads((REPO / "docs/evaluation/evaluation_dataset.json").read_text(encoding="utf-8"))
    errata = json.loads((REPO / "docs/evaluation/evaluation_errata.v1.0.2.json").read_text(encoding="utf-8"))
    dev = set(errata["dev_subset"])
    queries = {q["id"]: q["query"] for q in base["queries"]}
    production = sorted({c["accession"] for c in chunks if c["group"] == "production_c2_v1_e1"})
    instances = []
    for case_id, rule in RULES.items():
        assert case_id in dev, case_id  # never a held-out or supplemental case
        eligible = [acc for acc in production if gold_for(by_acc[acc], rule)]
        n = ISSUER_COUNT.get(case_id, 1)
        groups = [eligible[i : i + n] for i in range(0, len(eligible), n)][:BINDINGS_PER_CASE]
        for group in groups:
            if len(group) < n:
                continue
            gold = [cid for acc in group for cid in gold_for(by_acc[acc], rule)]
            instances.append({
                "case_id": case_id, "query": queries[case_id], "accessions": group,
                "ciks": [by_acc[a][0]["cik"] for a in group], "gold_chunk_ids": gold,
                "gold_text_sha256": [c["text_sha256"] for a in group for c in by_acc[a] if c["chunk_id"] in set(gold)],
            })
    write_json(EVIDENCE / "dev_annotations.json", {
        "partition": "dev (errata v1.0.2 dev_subset)", "label_type": "silver, structural (heading_path rule), model-defined",
        "rules": RULES, "instances": instances,
    })
    per_instance = []
    for inst in instances:
        ranked = bm25(inst["query"], inst["ciks"], 100)
        m = metrics(ranked, set(inst["gold_chunk_ids"]))
        per_instance.append({"case_id": inst["case_id"], "accessions": inst["accessions"], "gold": len(inst["gold_chunk_ids"]), **m})
    # live regression acceptance (BM25 only)
    live = json.loads((REPO / "docs/verification/closure_20261129/live_evaluation.json").read_text(encoding="utf-8"))
    acceptance = []
    for case in live["cases"]:
        cites = [c for c in case["citations"] if c.get("kind") == "chunk"]
        if not cites:
            continue
        ciks = sorted({c["cik"] for c in cites})
        ranked = bm25(case["question"], ciks, 100)
        rank_of = {cid: i + 1 for i, cid in enumerate(ranked)}
        text_of = {c["chunk_id"]: norm(c["text"]) for c in chunks}
        acc_of = {c["chunk_id"]: c["accession"] for c in chunks}
        for cite in cites:
            excerpt = norm(cite["excerpt"])[:200]
            matches = [cid for cid in text_of if acc_of[cid] == cite["accession"] and excerpt and excerpt in text_of[cid]]
            best = min((rank_of.get(cid, 10**6) for cid in matches), default=None)
            acceptance.append({"case": case["id"], "found_in_corpus": bool(matches), "bm25_rank": best if best and best < 10**6 else None,
                               "production_lexical_rank": cite["retrieval_scores"].get("lexical_rank"),
                               "production_dense_rank": cite["retrieval_scores"].get("dense_rank")})
    found = [a for a in acceptance if a["found_in_corpus"]]
    result = {
        "engine": "local Qdrant 1.20.2, production BM25 text index and query body (k=1.2, b=0.75)",
        "dev": {"instances": len(per_instance), "mean": mean([{k: v for k, v in r.items() if k not in ('case_id', 'accessions', 'gold')} for r in per_instance]), "per_instance": per_instance},
        "live_regression_acceptance_bm25": {
            "citations": len(acceptance), "found_in_corpus": len(found),
            **{f"retrieved_within_{k}": sum(1 for a in found if a["bm25_rank"] and a["bm25_rank"] <= k) for k in (8, 20, 40, 100)},
            "per_citation": acceptance,
        },
    }
    write_json(EVIDENCE / "lexical_results.json", result)
    print(json.dumps({"dev": result["dev"]["mean"], "live": {k: v for k, v in result["live_regression_acceptance_bm25"].items() if k != "per_citation"}}, indent=1))
    call("DELETE", f"/collections/{COLLECTION}")


if __name__ == "__main__":
    main()
