"""Synthetic B1 / B2 / Option A mechanism experiments over the deterministic fixture.

Stdlib only; offline; no Qdrant/IIT/SEC/Supabase. Output is deterministic (no timestamps), so two
runs with the same arguments produce byte-identical JSON.

WHAT THIS SHOWS: how the *mathematical* contracts of B1, B2 and Option A behave on a planted-needle
fixture (candidate-recall ceiling, later-unit evidence, fixed-K overflow, unit-count bias probe).
WHAT THIS DOES NOT SHOW: anything about Qdrant (server or client), HNSW recall, latency, storage, or
how real BGE vectors / real CII chunks behave. See CONFORMANCE_AND_EXPERIMENT_PLAN.md.

Usage (from the repository root):
  python -B experiments/d06-qdrant-conformance/run_synthetic_experiments.py --markdown
  python -B experiments/d06-qdrant-conformance/run_synthetic_experiments.py --json results.json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, defaultdict

from d06_fixture import DEFAULT_DIM, DEFAULT_SEED, build_fixture, fixture_digest
from d06_oracle import (
    b1_scores, b2_ranking, dot, dot_f32_sequential, normalize_f32, option_a_ranking,
    rank, reciprocal_rank, row_dots, store_points,
)

K = 10
PREFETCH_MODES = ("first", "mean")
A_SLOTS = (1, 2, 3, 4, 8)


def _r(x: float) -> float:
    return round(x, 6)


def _mean(xs: list[float]) -> float | None:
    return _r(math.fsum(xs) / len(xs)) if xs else None


def _percentile(xs: list[float], p: float) -> float:
    s = sorted(xs)
    return _r(s[min(len(s) - 1, max(0, math.ceil(p * len(s)) - 1))])  # nearest-rank


def _stratum(kind: str, target_rows: int) -> str:
    if kind == "tail":
        return "tail"
    return "head_single_unit" if target_rows == 1 else "head_multi_unit"


def run(*, seed: int, n_points: int, n_queries: int, dim: int) -> dict:
    fx = build_fixture(seed=seed, n_points=n_points, n_queries=n_queries, dim=dim)
    raw = {p.point_id: p.rows for p in fx.points}
    stored = store_points(raw)
    n_rows = {pid: len(r) for pid, r in stored.items()}
    total_rows = sum(n_rows.values())

    # Prefetch-vector HYPOTHESES (CII has no chunk-level vector; see plan section 5).
    #  first: the first unit's vector (what a head-truncated whole-chunk embedding would approximate)
    #  mean : L2-normalised centroid of the unit vectors (needs application-side aggregation)
    prefetch = {
        "first": {pid: rows[0] for pid, rows in stored.items()},
        "mean": {
            pid: normalize_f32([math.fsum(r[i] for r in rows) / len(rows) for i in range(dim)])
            for pid, rows in stored.items()
        },
    }
    depths = sorted({10, 25, 50, 100, 200, n_points} & set(range(1, n_points + 1)))

    configs: list[tuple[str, dict]] = [("B1", {})]
    configs += [(f"B2/{m}/depth={d}", {"mode": m, "depth": d}) for m in PREFETCH_MODES for d in depths]
    for ov in ("fail_closed", "truncate"):
        configs += [(f"A/{ov}/K={k}", {"k": k, "overflow": ov, "slot_limit": None}) for k in A_SLOTS]
        configs.append((f"A/{ov}/K=4/slot_limit=20", {"k": 4, "overflow": ov, "slot_limit": 20}))

    acc: dict[str, dict] = {
        name: {"hit": defaultdict(list), "rr": defaultdict(list), "ov": [], "ceil": defaultdict(list),
               "excl_target": [], "cost": []}
        for name, _ in configs
    }
    bias: dict[int, list[float]] = defaultdict(list)
    noise: list[float] = []
    strata_counts: Counter[str] = Counter()

    for qi, q in enumerate(fx.queries):
        qrow = normalize_f32(q.row)
        dots = row_dots(stored, qrow)
        b1 = b1_scores(dots)
        b1_ids = [pid for pid, _ in rank(b1)]
        b1_top = set(b1_ids[:K])
        relevant = {q.target_point_id}
        stratum = _stratum(q.kind, n_rows[q.target_point_id])
        strata_counts[stratum] += 1
        for pid, s in b1.items():
            if pid != q.target_point_id:
                bias[n_rows[pid]].append(s)
        if qi < 5:  # numeric noise floor sample: float32-sequential vs exactly-rounded dot
            for pid in list(stored)[:60]:
                for r in stored[pid]:
                    noise.append(abs(dot_f32_sequential(qrow, r) - dot(qrow, r)))
        pf_dots = {m: ({pid: d[0] for pid, d in dots.items()} if m == "first"
                       else {pid: dot(qrow, v) for pid, v in prefetch[m].items()})
                   for m in PREFETCH_MODES}

        for name, p in configs:
            a = acc[name]
            if name == "B1":
                ranked_ids, cand, excluded = b1_ids, None, []
                cost = total_rows
            elif name.startswith("B2/"):
                ranked, cand = b2_ranking(b1, pf_dots[p["mode"]], p["depth"])
                ranked_ids, excluded = [pid for pid, _ in ranked], []
                cost = n_points + sum(n_rows[pid] for pid in cand)
            else:
                ranked, excluded = option_a_ranking(dots, p["k"], overflow=p["overflow"], slot_limit=p["slot_limit"])
                ranked_ids, cand = [pid for pid, _ in ranked], None
                live = [n for n in n_rows.values() if p["overflow"] == "truncate" or n <= p["k"]]
                cost = sum(min(n, p["k"]) for n in live)
            a["hit"][stratum].append(1.0 if q.target_point_id in ranked_ids[:K] else 0.0)
            a["hit"]["all"].append(a["hit"][stratum][-1])
            rr = reciprocal_rank(ranked_ids, relevant)
            a["rr"][stratum].append(rr), a["rr"]["all"].append(rr)
            a["ov"].append(len(set(ranked_ids[:K]) & b1_top) / K)
            a["cost"].append(cost)
            a["excl_target"].append(1.0 if q.target_point_id in excluded else 0.0)
            if cand is not None:
                c = 1.0 if q.target_point_id in cand else 0.0
                a["ceil"][stratum].append(c), a["ceil"]["all"].append(c)

    out_configs = []
    for name, p in configs:
        a = acc[name]
        m: dict = {
            "recall_at_10": {s: _mean(a["hit"][s]) for s in ("all", "head_single_unit", "head_multi_unit", "tail")},
            "mrr_all": _mean(a["rr"]["all"]),
            "top10_overlap_with_b1": _mean(a["ov"]),
            "row_dots_per_query_full_scan_proxy": _mean(a["cost"]),
        }
        if name.startswith("B2/"):
            m["candidate_ceiling"] = {s: _mean(a["ceil"][s]) for s in ("all", "head_single_unit", "head_multi_unit", "tail")}
        if name.startswith("A/fail_closed"):
            ex = [pid for pid, n in n_rows.items() if n > p["k"]]
            m["points_excluded_fraction"] = _r(len(ex) / n_points)
            m["queries_whose_target_is_excluded"] = _mean(a["excl_target"])
        out_configs.append({"name": name, "params": p, "metrics": m})

    return {
        "meta": {
            "fixture_version": fx.version, "seed": seed, "dim": dim, "n_points": n_points,
            "n_queries": n_queries, "k": K, "fixture_sha256": fixture_digest(fx),
            "prefetch_modes": list(PREFETCH_MODES), "depths": depths,
        },
        "units": {
            "total_rows": total_rows,
            "multi_unit_points": sum(1 for n in n_rows.values() if n > 1),
            "rows_per_point_histogram": {str(k): v for k, v in sorted(Counter(n_rows.values()).items())},
            "query_strata": dict(sorted(strata_counts.items())),
        },
        "configs": out_configs,
        "unit_count_bias_probe": {
            str(r): {"n_scores": len(v), "mean_b1_score_of_non_target_points": _mean(v),
                     "p95": _percentile(v, 0.95)}
            for r, v in sorted(bias.items())
        },
        "numeric_noise_floor": {
            "pairs": len(noise), "max_abs_diff_f32_sequential_vs_exact": float(f"{max(noise):.3e}"),
            "mean_abs_diff": float(f"{math.fsum(noise) / len(noise):.3e}"),
        },
    }


def to_markdown(res: dict) -> str:
    m, lines = res["meta"], []
    lines.append(f"fixture {m['fixture_version']} seed={m['seed']} dim={m['dim']} points={m['n_points']} "
                 f"queries={m['n_queries']} sha256={m['fixture_sha256']}")
    lines.append(f"units: {res['units']}")
    lines.append("")
    lines.append("| config | R@10 all | head 1-unit | head multi | tail | MRR | top10 vs B1 | ceiling all | ceiling tail | excl. pts | cost proxy |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for c in res["configs"]:
        x, r = c["metrics"], c["metrics"]["recall_at_10"]
        ce = x.get("candidate_ceiling", {})
        lines.append(
            f"| {c['name']} | {r['all']} | {r['head_single_unit']} | {r['head_multi_unit']} | {r['tail']} | "
            f"{x['mrr_all']} | {x['top10_overlap_with_b1']} | {ce.get('all', '')} | {ce.get('tail', '')} | "
            f"{x.get('points_excluded_fraction', '')} | {x['row_dots_per_query_full_scan_proxy']} |")
    lines.append("")
    lines.append("unit-count bias probe (B1 score of NON-target points by their row count):")
    for r, v in res["unit_count_bias_probe"].items():
        lines.append(f"  rows={r}: n={v['n_scores']} mean={v['mean_b1_score_of_non_target_points']} p95={v['p95']}")
    lines.append(f"numeric noise floor: {res['numeric_noise_floor']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--points", type=int, default=400)
    ap.add_argument("--queries", type=int, default=120)
    ap.add_argument("--dim", type=int, default=DEFAULT_DIM)
    ap.add_argument("--json", metavar="PATH", help="write deterministic JSON results to PATH")
    ap.add_argument("--markdown", action="store_true", help="print markdown tables to stdout")
    a = ap.parse_args(argv)
    res = run(seed=a.seed, n_points=a.points, n_queries=a.queries, dim=a.dim)
    if a.json:
        with open(a.json, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(res, fh, indent=1, sort_keys=True)
            fh.write("\n")
    if a.markdown or not a.json:
        print(to_markdown(res))
    print(f"python {sys.version.split()[0]} | fixture sha256 {res['meta']['fixture_sha256']}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
