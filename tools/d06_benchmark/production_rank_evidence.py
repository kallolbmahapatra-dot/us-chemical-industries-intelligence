"""Dense vs lexical contribution in PRODUCTION hybrid retrieval (index c2_v1_e1, real IIT BGE vectors).

Source: the read-only backup's ``cii.answer_evidence.retrieval_scores`` (every evidence item placed
before the model in 58 production runs, 2026-11-28/29) joined to ``cii.query_run``; and the 61
filing-text citations of the 15-question live regression set (closure pass), which were verified
verbatim against sec.gov. Production ran dense_k = lexical_k = 40, RRF k = 60, MaxSim (max) roll-up.

This is observational evidence about the deployed configuration, not a labelled benchmark: it shows
how often final evidence would have been missed by dense-only or lexical-only retrieval and how
deep in each candidate list it came from (candidate-K headroom).

Usage: ``python production_rank_evidence.py <backup_dir>``. Writes ``production_rank_evidence.json``."""

from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

from common import EVIDENCE, REPO, load_jsonl_gz, write_json


def classify(scores: dict) -> str:
    dense = scores.get("dense_rank") is not None
    lexical = scores.get("lexical_rank") is not None
    return "both" if dense and lexical else "dense_only" if dense else "lexical_only" if lexical else "neither"


def summarize(rows: list[dict]) -> dict:
    kinds = collections.Counter(classify(r) for r in rows)
    dense_ranks = sorted(r["dense_rank"] for r in rows if r.get("dense_rank") is not None)
    lexical_ranks = sorted(r["lexical_rank"] for r in rows if r.get("lexical_rank") is not None)

    def dist(values):
        if not values:
            return None
        return {
            "n": len(values),
            "max": values[-1],
            "p90": values[int(0.9 * (len(values) - 1))],
            "over_20": sum(1 for v in values if v > 20),
            "over_30": sum(1 for v in values if v > 30),
        }

    return {"items": len(rows), "by_source": dict(kinds), "dense_rank": dist(dense_ranks), "lexical_rank": dist(lexical_ranks)}


def main() -> None:
    backup = Path(sys.argv[1])
    evidence = load_jsonl_gz(backup / "cii.answer_evidence.jsonl.gz")
    scores = []
    for row in evidence:
        raw = row.get("retrieval_scores")
        if isinstance(raw, str):
            try:
                raw = json.loads(raw.replace("'", '"').replace("None", "null"))
            except json.JSONDecodeError:
                raw = None
        if isinstance(raw, dict) and ("dense_rank" in raw or "lexical_rank" in raw):
            scores.append(raw)
    live = json.loads((REPO / "docs/verification/closure_20261129/live_evaluation.json").read_text(encoding="utf-8"))
    cited = [
        c["retrieval_scores"]
        for case in live["cases"]
        for c in case["citations"]
        if c.get("kind") == "chunk" and isinstance(c.get("retrieval_scores"), dict)
    ]
    result = {
        "source": "production c2_v1_e1 (dense_k=40, lexical_k=40, rrf_k=60, MaxSim) — observational",
        "answer_evidence_all_runs": summarize(scores),
        "live_regression_verified_citations": summarize(cited),
    }
    write_json(EVIDENCE / "production_rank_evidence.json", result)
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
