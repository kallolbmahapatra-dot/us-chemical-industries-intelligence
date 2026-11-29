"""Units-per-chunk distribution per budget (unit-count bias exposure of max/MaxSim aggregation),
overall and for long filings (top quartile by chunk count). Writes ``unit_distribution.json``."""

from __future__ import annotations

import collections
import json
import sys

from common import CACHE, EVIDENCE, write_json

budgets = sys.argv[1:] or ["256", "384", "448", "480", "500", "511"]
chunks = {json.loads(l)["chunk_id"]: json.loads(l) for l in (CACHE / "chunks.jsonl").open(encoding="utf-8")}
per_filing = collections.Counter(c["accession"] for c in chunks.values())
cut = sorted(per_filing.values())[int(0.75 * (len(per_filing) - 1))]
long_filings = {a for a, n in per_filing.items() if n >= cut}
out = {"long_filing_threshold_chunks": cut, "long_filings": len(long_filings), "budgets": {}}
for budget in budgets:
    dist, dist_long = collections.Counter(), collections.Counter()
    by_type = collections.defaultdict(collections.Counter)
    for line in (CACHE / f"plans_{budget}.jsonl").open(encoding="utf-8"):
        plan = json.loads(line)
        if plan["status"] != "planned":
            continue
        n = len(plan["units"])
        dist[n] += 1
        chunk = chunks[plan["chunk_id"]]
        by_type[chunk["content_type"]][n] += 1
        if chunk["accession"] in long_filings:
            dist_long[n] += 1
    out["budgets"][budget] = {
        "units_per_chunk": dict(sorted(dist.items())),
        "units_per_chunk_long_filings": dict(sorted(dist_long.items())),
        "by_content_type": {k: dict(sorted(v.items())) for k, v in by_type.items()},
    }
write_json(EVIDENCE / "unit_distribution.json", out)
print(json.dumps({b: v["units_per_chunk"] for b, v in out["budgets"].items()}))
