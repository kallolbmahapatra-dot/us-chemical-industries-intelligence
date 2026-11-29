"""Print the markdown results table of a partition from ``dense_results_<partition>.json``."""

from __future__ import annotations

import json
import sys

from common import EVIDENCE

LABELS = {
    "bm25": "BM25 only",
    "dense_mv_max_480": "Dense only, MaxSim, 480",
    "hybrid_mv_max_480_k40": "**Hybrid, MaxSim, 480, K 40 (selected)**",
    "hybrid_mv_max_480_k20": "Hybrid, MaxSim, 480, K 20",
    "hybrid_mv_max_480_k80": "Hybrid, MaxSim, 480, K 80",
    "hybrid_mv_max_384_k40": "Hybrid, MaxSim, 384, K 40",
    "hybrid_mv_max_511_k40": "Hybrid, MaxSim, 511, K 40",
    "hybrid_unit_max_480_k40": "Hybrid, unit points + max, 480",
    "hybrid_unit_mean_480_k40": "Hybrid, unit points + mean, 480",
    "hybrid_unit_top2_480_k40": "Hybrid, unit points + top-2 sum, 480",
    "hybrid_unit_lognorm_480_k40": "Hybrid, unit points + log-count norm, 480",
    "hybrid_whole_511_k40": "Hybrid, whole chunk only where it fits 511",
    "dense_whole_511": "Dense, whole chunk only where it fits 511",
}
COLS = ("ndcg@10", "mrr@10", "recall@5", "recall@10", "recall@20", "recall@40", "final_gold_recall", "citation_precision_proxy")

partition = sys.argv[1] if len(sys.argv) > 1 else "dev"
data = json.loads((EVIDENCE / f"dense_results_{partition}.json").read_text(encoding="utf-8"))
print("| System | nDCG@10 | MRR@10 | R@5 | R@10 | R@20 | R@40 | Final gold recall | Citation-precision proxy |")
print("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
for name, label in LABELS.items():
    entry = data["systems"].get(name)
    if not entry or not entry["mean"]:
        continue
    cells = [f"{entry['mean'][c]:.3f}" for c in COLS]
    if name == "hybrid_mv_max_480_k40":
        cells = [f"**{c}**" for c in cells]
    print(f"| {label} | " + " | ".join(cells) + " |")
