"""Dense, lexical and hybrid retrieval on the benchmark corpus (real local BGE vectors).

Systems (canonical chunks are always the evaluation units; dense hits roll up to chunks BEFORE
fusion and de-duplication):
  dense, layout ``mv``: multivector MaxSim per chunk (= max over the chunk's units; K counts chunks).
    Exact search in numpy; ``--qdrant-check`` confirms Qdrant 1.20.2 returns the same ranking.
  dense, layout ``unit``: one point per unit; the top-K UNITS are rolled up to chunks with
    max | mean | top2 (sum of the two best) | lognorm (sum / (1 + ln n)), over the retrieved units.
  dense, layout ``whole``: one vector per chunk only where the whole chunk fits 511 tokens; the
    rest is not dense-indexed (no truncation), so those chunks can only come from BM25.
  bm25: local Qdrant full-text BM25 with the production text index and query body.
  hybrid: RRF (k = 60) of dense top-K and BM25 top-K, ties by dense rank, lexical rank, filing
    date desc, chunk id (``cii.retrieval.fusion.fusion_key``), then the production selection:
    duplicate collapse by text hash, relevance rule (``lexical_coverage >= 0.3``; dense tau
    disabled as in production), ``per_issuer_min`` / ``final_k`` as the hybrid_retrieve tool sets
    them, and one broadening (K doubled) when an issuer in scope has no item.

Metrics: hit/recall@5,10,20,40, MRR@10, nDCG@10 (binary) on the ranked list; on the final evidence
(<= final_k items): gold recall, citation-precision proxy (share of final items that are gold),
issuer coverage; broadening rate. Paired comparisons: per-query nDCG@10 win/tie/loss and a paired
bootstrap 95 % CI (10,000 resamples, seed 20261130).

Usage: ``python dense_eval.py dev|heldout|live [--qdrant-check]``. Writes ``dense_results_<p>.json``."""

from __future__ import annotations

import json
import math
import random
import sys
import time
from collections import defaultdict
from types import SimpleNamespace

import numpy as np
from common import CACHE, EVIDENCE, REPO, write_json
from embed import LocalBge
from qdrant_bench import call, create, payload, placeholder, upsert

from cii.contracts.agent import industry_final_k
from cii.contracts.ids import issuer_id_for
from cii.retrieval.fusion import select_final
from cii.retrieval.text import lexical_coverage

RRF_K = 60
LEX = "d06bench_lexical"
KS = (5, 10, 20, 40)
AGGS = ("max", "mean", "top2", "lognorm")
SEED = 20261130


def aggregate(scores: list[float], how: str) -> float:
    if how == "max":
        return max(scores)
    if how == "mean":
        return sum(scores) / len(scores)
    if how == "top2":
        return sum(sorted(scores, reverse=True)[:2])
    if how == "lognorm":
        return sum(scores) / (1 + math.log(len(scores)))
    raise ValueError(how)


class Corpus:
    def __init__(self) -> None:
        self.chunks = {json.loads(l)["chunk_id"]: json.loads(l) for l in (CACHE / "chunks.jsonl").open(encoding="utf-8")}
        self.by_cik: dict[str, list[str]] = defaultdict(list)
        for cid, c in self.chunks.items():
            self.by_cik[c["cik"]].append(cid)
        self.budgets: dict[str, tuple[np.ndarray, list[dict], dict[str, list[int]]]] = {}

    def budget(self, b: str):
        if b not in self.budgets:
            vectors = np.load(CACHE / f"vectors_{b}.npy")
            rows = [json.loads(l) for l in (CACHE / f"units_{b}.jsonl").open(encoding="utf-8")]
            by_chunk: dict[str, list[int]] = defaultdict(list)
            for i, r in enumerate(rows):
                by_chunk[r["chunk_id"]].append(i)
            self.budgets[b] = (vectors, rows, by_chunk)
        return self.budgets[b]


def dense_rank(corpus: Corpus, qv: np.ndarray, ciks: list[str], *, budget: str, layout: str, agg: str, k: int) -> list[tuple[str, float]]:
    vectors, rows, by_chunk = corpus.budget(budget)
    scope = [cid for cik in ciks for cid in corpus.by_cik[cik]]
    if layout == "whole":
        scope = [cid for cid in scope if len(by_chunk.get(cid, [])) == 1]
        scored = [(float(vectors[by_chunk[cid][0]] @ qv), cid) for cid in scope]
    elif layout == "mv":
        scored = [(float(np.max(vectors[by_chunk[cid]] @ qv)), cid) for cid in scope if cid in by_chunk]
    else:  # unit points: top-k units, then roll-up over retrieved units only
        idx = [i for cid in scope for i in by_chunk.get(cid, [])]
        sims = vectors[idx] @ qv
        top = np.argsort(-sims, kind="stable")[:k]
        groups: dict[str, list[float]] = defaultdict(list)
        for t in top:
            groups[rows[idx[t]]["chunk_id"]].append(float(sims[t]))
        scored = [(aggregate(v, agg), cid) for cid, v in groups.items()]
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [(cid, s) for s, cid in scored[:k]]


def bm25(query: str, ciks: list[str], limit: int) -> list[str]:
    body = {
        "query": {"text": {"query": query, "scoring": {"bm25": {"k": 1.2, "b": 0.75}}}},
        "using": "lexical_text",
        "filter": {"must": [{"key": "issuer_ids", "match": {"any": [str(issuer_id_for(c)) for c in ciks]}},
                            {"key": "doc_status", "match": {"value": "active"}}]},
        "limit": limit, "with_payload": False,
    }
    return [str(p["id"]) for p in call("POST", f"/collections/{LEX}/points/query", body)["result"]["points"]]


def rrf(corpus: Corpus, dense: list[str], lexical: list[str]) -> list[str]:
    d = {cid: i + 1 for i, cid in enumerate(dense)}
    l = {cid: i + 1 for i, cid in enumerate(lexical)}
    keys = []
    for cid in set(d) | set(l):
        score = (1 / (RRF_K + d[cid]) if cid in d else 0) + (1 / (RRF_K + l[cid]) if cid in l else 0)
        date = int(corpus.chunks[cid]["filing_date"].replace("-", ""))
        keys.append(((-score, d.get(cid, math.inf), l.get(cid, math.inf), -date, cid), cid))
    keys.sort()
    return [cid for _, cid in keys]


def select(corpus: Corpus, query: str, fused: list[str], ciks: list[str]) -> list[str]:
    seen, kept = set(), []
    for cid in fused:  # collapse identical text (one filing per issuer here: keep best-ranked)
        h = corpus.chunks[cid]["text_sha256"]
        if h not in seen:
            seen.add(h)
            kept.append(cid)
    relevant = [cid for cid in kept if lexical_coverage(query, corpus.chunks[cid]["embed_text"]) >= 0.3]
    scope = [issuer_id_for(c) for c in ciks]
    final_k, per_min = (industry_final_k(len(ciks)), 1) if len(ciks) > 1 else (8, 0)
    hits = [SimpleNamespace(payload=SimpleNamespace(issuer_ids=[issuer_id_for(corpus.chunks[c]["cik"])]), cid=c) for c in relevant]
    return [h.cid for h in select_final(hits, scope=scope, per_issuer_min=per_min, final_k=final_k)]


def ranked_metrics(ranked: list[str], gold: set[str]) -> dict:
    out = {}
    for k in KS:
        hits = sum(1 for c in ranked[:k] if c in gold)
        out[f"hit@{k}"] = int(hits > 0)
        out[f"recall@{k}"] = hits / min(len(gold), k)
    first = next((i for i, c in enumerate(ranked[:10]) if c in gold), None)
    out["mrr@10"] = 0.0 if first is None else 1 / (first + 1)
    dcg = sum(1 / math.log2(i + 2) for i, c in enumerate(ranked[:10]) if c in gold)
    out["ndcg@10"] = dcg / sum(1 / math.log2(i + 2) for i in range(min(10, len(gold))))
    return out


def final_metrics(corpus: Corpus, final: list[str], gold: set[str], ciks: list[str]) -> dict:
    gold_in = sum(1 for c in final if c in gold)
    covered = {corpus.chunks[c]["cik"] for c in final}
    return {
        "final_items": len(final),
        "final_gold_recall": gold_in / min(len(gold), max(1, len(final))) if final else 0.0,
        "final_any_gold": int(gold_in > 0),
        "citation_precision_proxy": gold_in / len(final) if final else 0.0,
        "issuer_coverage": len(covered & set(ciks)) / len(ciks),
        "issuer_correct": int(all(corpus.chunks[c]["cik"] in ciks for c in final)),
    }


def run_hybrid(corpus, qv, inst, lexical200, *, budget, layout, agg, k):
    dense = [c for c, _ in dense_rank(corpus, qv, inst["ciks"], budget=budget, layout=layout, agg=agg, k=k)]
    fused = rrf(corpus, dense, lexical200[:k])
    final = select(corpus, inst["query"], fused, inst["ciks"])
    broadened = len({corpus.chunks[c]["cik"] for c in final}) < len(inst["ciks"]) or not final
    if broadened:
        dense = [c for c, _ in dense_rank(corpus, qv, inst["ciks"], budget=budget, layout=layout, agg=agg, k=2 * k)]
        fused = rrf(corpus, dense, lexical200[: 2 * k])
        final = select(corpus, inst["query"], fused, inst["ciks"])
    return fused, final, broadened


def bootstrap(a: list[float], b: list[float]) -> dict:
    diffs = [x - y for x, y in zip(a, b, strict=True)]
    rng = random.Random(SEED)
    n = len(diffs)
    means = sorted(sum(diffs[rng.randrange(n)] for _ in range(n)) / n for _ in range(10000))
    return {
        "mean_diff": round(sum(diffs) / n, 4),
        "ci95": [round(means[249], 4), round(means[9749], 4)],
        "wins": sum(1 for d in diffs if d > 1e-9), "ties": sum(1 for d in diffs if abs(d) <= 1e-9),
        "losses": sum(1 for d in diffs if d < -1e-9),
    }


def mean_of(rows: list[dict]) -> dict:
    return {k: round(sum(r[k] for r in rows) / len(rows), 4) for k in rows[0]}


def systems_for(partition: str) -> list[dict]:
    systems = [{"name": "bm25"}]
    if partition != "dev":  # confirmation / acceptance: the selected configuration and references
        return systems + [
            {"name": "dense_mv_max_480", "kind": "dense", "budget": "480", "layout": "mv", "agg": "max", "k": 40},
            {"name": "hybrid_mv_max_480_k40", "kind": "hybrid", "budget": "480", "layout": "mv", "agg": "max", "k": 40},
        ]
    for budget in ("384", "480", "511"):
        systems.append({"name": f"dense_mv_max_{budget}", "kind": "dense", "budget": budget, "layout": "mv", "agg": "max", "k": 40})
        for k in (20, 40, 80):
            systems.append({"name": f"hybrid_mv_max_{budget}_k{k}", "kind": "hybrid", "budget": budget, "layout": "mv", "agg": "max", "k": k})
    for agg in AGGS:
        systems.append({"name": f"dense_unit_{agg}_480", "kind": "dense", "budget": "480", "layout": "unit", "agg": agg, "k": 40})
        systems.append({"name": f"hybrid_unit_{agg}_480_k40", "kind": "hybrid", "budget": "480", "layout": "unit", "agg": agg, "k": 40})
    systems.append({"name": "dense_whole_511", "kind": "dense", "budget": "511", "layout": "whole", "agg": "max", "k": 40})
    systems.append({"name": "hybrid_whole_511_k40", "kind": "hybrid", "budget": "511", "layout": "whole", "agg": "max", "k": 40})
    return systems


def unit_bias(corpus: Corpus, ranked: list[str], ciks: list[str], gold: set[str], budget: str = "480") -> tuple[float, float, float]:
    _, _, by_chunk = corpus.budget(budget)
    multi = lambda cids: (sum(1 for c in cids if len(by_chunk.get(c, [])) >= 2) / len(cids)) if cids else 0.0  # noqa: E731
    scope = [cid for cik in ciks for cid in corpus.by_cik[cik]]
    return multi(ranked[:10]), multi(scope), multi(list(gold))


def main() -> None:
    partition = sys.argv[1]
    qdrant_check = "--qdrant-check" in sys.argv
    corpus = Corpus()
    files = {"dev": "dev_annotations.json", "heldout": "heldout_annotations.json", "live": "live_bindings.json"}
    instances = json.loads((EVIDENCE / files[partition]).read_text(encoding="utf-8"))["instances"]
    create(LEX, multivector=False, lexical=True)
    upsert(LEX, [{"id": c["chunk_id"], "vector": {"dense": placeholder(c["chunk_id"], 1)[0]}, "payload": payload(c)} for c in corpus.chunks.values()])
    model = LocalBge()
    started = time.perf_counter()
    qvecs = model.embed([inst["query"] for inst in instances])
    query_embed_ms = (time.perf_counter() - started) * 1000 / len(instances)
    systems = systems_for(partition)
    per_system: dict[str, list[dict]] = defaultdict(list)
    bias: dict[str, list[tuple[float, float, float]]] = defaultdict(list)
    broadening: dict[str, int] = defaultdict(int)
    latency: dict[str, list[float]] = defaultdict(list)
    finals_by_system: dict[str, list[list[str]]] = defaultdict(list)
    for qi, inst in enumerate(instances):
        gold = set(inst.get("gold_chunk_ids") or [])
        t = time.perf_counter()
        lexical = bm25(inst["query"], inst["ciks"], 200)
        latency["bm25_k200"].append((time.perf_counter() - t) * 1000)
        for s in systems:
            if s["name"] == "bm25":
                ranked = lexical
                final = select(corpus, inst["query"], lexical[:40], inst["ciks"])
            elif s["kind"] == "dense":
                t = time.perf_counter()
                ranked = [c for c, _ in dense_rank(corpus, qvecs[qi], inst["ciks"], budget=s["budget"], layout=s["layout"], agg=s["agg"], k=s["k"])]
                latency[s["name"]].append((time.perf_counter() - t) * 1000)
                final = select(corpus, inst["query"], ranked, inst["ciks"])
                bias[s["name"]].append(unit_bias(corpus, ranked, inst["ciks"], gold))
            else:
                ranked, final, broadened = run_hybrid(corpus, qvecs[qi], inst, lexical, budget=s["budget"], layout=s["layout"], agg=s["agg"], k=s["k"])
                broadening[s["name"]] += int(broadened)
            finals_by_system[s["name"]].append(final)
            if gold:
                per_system[s["name"]].append({**ranked_metrics(ranked, gold), **final_metrics(corpus, final, gold, inst["ciks"])})
    result: dict = {
        "partition": partition, "instances": len(instances),
        "model": {"revision": "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a", "sha256": "828e1496d7fabb79cfa4dcd84fa38625c0d3d21da474a00f08db0f559940cf35"},
        "query_embedding_ms_per_query_local_cpu": round(query_embed_ms, 1),
        "systems": {},
    }
    for s in systems:
        rows = per_system[s["name"]]
        entry = {"config": s, "mean": mean_of(rows) if rows else None}
        if s["name"] in bias:
            b = bias[s["name"]]
            top, scope, gold_share = (sum(x[i] for x in b) / len(b) for i in range(3))
            entry["unit_count_bias"] = {"multi_unit_share_top10": round(top, 4), "multi_unit_share_scope": round(scope, 4),
                                        "multi_unit_share_gold": round(gold_share, 4), "lift_vs_scope": round(top / scope, 3) if scope else None}
        if s["name"] in broadening:
            entry["broadening_rate"] = round(broadening[s["name"]] / len(instances), 4)
        if s["name"] in latency:
            v = sorted(latency[s["name"]])
            entry["exact_search_ms_p50"] = round(v[len(v) // 2], 2)
        result["systems"][s["name"]] = entry
    result["bm25_query_ms_p50"] = round(sorted(latency["bm25_k200"])[len(latency["bm25_k200"]) // 2], 2)
    if per_system:
        ref = "hybrid_mv_max_480_k40"
        nd = {name: [r["ndcg@10"] for r in rows] for name, rows in per_system.items()}
        rec = {name: [r["final_gold_recall"] for r in rows] for name, rows in per_system.items()}
        comparisons = {}
        for name in nd:
            if name != ref:
                comparisons[f"{ref} vs {name}"] = {"ndcg@10": bootstrap(nd[ref], nd[name]), "final_gold_recall": bootstrap(rec[ref], rec[name])}
        if "dense_mv_max_480" in nd:
            for name in [n for n in nd if n.startswith("dense_") and n != "dense_mv_max_480"]:
                comparisons[f"dense_mv_max_480 vs {name}"] = {"ndcg@10": bootstrap(nd["dense_mv_max_480"], nd[name])}
        result["paired_comparisons"] = comparisons
        result["per_query"] = {name: [round(x, 4) for x in nd[name]] for name in nd}
    result["finals"] = {name: v for name, v in finals_by_system.items() if name in ("bm25", "dense_mv_max_480", "hybrid_mv_max_480_k40")}
    if qdrant_check and partition == "dev":
        result["qdrant_fidelity"] = qdrant_fidelity(corpus, instances, qvecs)
    write_json(EVIDENCE / f"dense_results_{partition}.json", result)
    call("DELETE", f"/collections/{LEX}")
    short = {n: {k: e["mean"][k] for k in ("ndcg@10", "mrr@10", "recall@10", "recall@40", "final_gold_recall", "citation_precision_proxy")} for n, e in result["systems"].items() if e["mean"]}
    print(json.dumps(short, indent=1))


def qdrant_fidelity(corpus: Corpus, instances: list[dict], qvecs: np.ndarray) -> dict:
    """Load the real 480 multivectors into local Qdrant and compare its MaxSim top-40 with numpy."""
    name = "d06bench_mv_real_480"
    create(name, multivector=True, lexical=False)
    vectors, _, by_chunk = corpus.budget("480")
    points = [{"id": cid, "vector": {"dense": vectors[idx].tolist()}, "payload": payload(corpus.chunks[cid])} for cid, idx in by_chunk.items()]
    upsert(name, points)
    same = total = 0
    overlap = []
    lat = []
    for qi, inst in enumerate(instances):
        mine = [c for c, _ in dense_rank(corpus, qvecs[qi], inst["ciks"], budget="480", layout="mv", agg="max", k=40)]
        body = {"query": [qvecs[qi].tolist()], "using": "dense", "limit": 40, "with_payload": False,
                "filter": {"must": [{"key": "issuer_ids", "match": {"any": [str(issuer_id_for(c)) for c in inst["ciks"]]}},
                                    {"key": "doc_status", "match": {"value": "active"}}]}}
        t = time.perf_counter()
        theirs = [str(p["id"]) for p in call("POST", f"/collections/{name}/points/query", body)["result"]["points"]]
        lat.append((time.perf_counter() - t) * 1000)
        total += 1
        same += int(mine == theirs)
        overlap.append(len(set(mine) & set(theirs)) / 40)
    call("DELETE", f"/collections/{name}")
    lat.sort()
    return {"queries": total, "identical_top40_order": same, "mean_top40_overlap": round(sum(overlap) / total, 4),
            "qdrant_multivector_query_ms_p50": round(lat[len(lat) // 2], 2)}


if __name__ == "__main__":
    main()
