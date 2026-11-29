"""Conformance of the offline pipeline with production (read-only backup of 2026-11-29, rev 0017).

1. Chunks: for each of the 18 filings indexed in c2_v1_e1, compare the multiset of ``text_sha256``
   of the offline c2 chunks with production ``cii.document_chunk`` (chunker c2, active, primary
   document of the filing).
2. Planner and tokenizer: for every production dense unit (planner v1, budget 480) whose chunk is
   reproduced offline, re-count the serialized input of the same span with the pinned tokenizer and
   compare the token count; and compare v1 spans with offline planner v2 spans at budget 480.

Usage: ``python verify_production_conformance.py <backup_dir>``. Writes
``production_conformance.json``."""

from __future__ import annotations

import collections
import json
import sys
from pathlib import Path
from uuid import UUID

from common import CACHE, EVIDENCE, load_jsonl_gz, pinned_tokenizer, write_json

from cii.contracts.documents import ChunkText
from cii.ingestion.dense_units import DenseSerializerV1


def main() -> None:
    backup = Path(sys.argv[1])
    filings = {r["filing_id"]: r for r in load_jsonl_gz(backup / "cii.filing.jsonl.gz")}
    prod_chunks = [
        r
        for r in load_jsonl_gz(backup / "cii.document_chunk.jsonl.gz")
        if r["chunker_id"] == "c2_section_recursive_v1" and r["status"] == "active"
    ]
    indexed = {r["chunk_id"] for r in load_jsonl_gz(backup / "cii.chunk_index_entry.jsonl.gz")}
    by_acc_prod: dict[str, collections.Counter[str]] = collections.defaultdict(collections.Counter)
    prod_by_hash: dict[tuple[str, str], dict] = {}
    for row in prod_chunks:
        if row["chunk_id"] not in indexed:
            continue  # only chunks of the serving index (the indexed 10-K)
        acc = filings[row["filing_id"]]["accession_number"]
        by_acc_prod[acc][row["text_sha256"]] += 1
        prod_by_hash[(acc, row["text_sha256"])] = row
    offline = [json.loads(line) for line in (CACHE / "chunks.jsonl").open(encoding="utf-8")]
    by_acc_off: dict[str, collections.Counter[str]] = collections.defaultdict(collections.Counter)
    off_by_hash: dict[tuple[str, str], dict] = {}
    for chunk in offline:
        if chunk["group"] != "production_c2_v1_e1":
            continue
        by_acc_off[chunk["accession"]][chunk["text_sha256"]] += 1
        off_by_hash[(chunk["accession"], chunk["text_sha256"])] = chunk
    per_filing = []
    for acc in sorted(by_acc_prod):
        prod, off = by_acc_prod[acc], by_acc_off.get(acc, collections.Counter())
        common = sum((prod & off).values())
        per_filing.append(
            {
                "accession": acc,
                "production_chunks": sum(prod.values()),
                "offline_chunks": sum(off.values()),
                "identical_text_sha256": common,
                "exact_match": prod == off,
            }
        )
    # embed_text identity (contextual header) for matching chunks
    embed_equal = sum(
        1
        for key, row in prod_by_hash.items()
        if key in off_by_hash
        and __import__("hashlib").sha256(off_by_hash[key]["embed_text"].encode()).hexdigest()
        == row["embed_text_sha256"]
    )
    # planner v1 units of production vs offline token counts
    plans = {r["chunk_id"]: r for r in load_jsonl_gz(backup / "cii.dense_unit_plan.jsonl.gz")}
    units = collections.defaultdict(list)
    for r in load_jsonl_gz(backup / "cii.dense_unit.jsonl.gz"):
        units[r["chunk_id"]].append(r)
    counter = pinned_tokenizer()
    token_equal = token_total = 0
    v1_v2_same_spans = v1_v2_compared = 0
    v2_plans = {}
    for line in (CACHE / "plans_480.jsonl").open(encoding="utf-8"):
        p = json.loads(line)
        v2_plans[p["chunk_id"]] = p
    prod_failed_now_planned = []
    for key, row in prod_by_hash.items():
        chunk = off_by_hash.get(key)
        if chunk is None:
            continue
        plan = plans.get(row["chunk_id"])
        serializer = DenseSerializerV1(
            ChunkText(chunk_id=UUID(chunk["chunk_id"]), text=chunk["text"], embed_text=chunk["embed_text"])
        )
        if plan is not None and plan["status"] == "planned":
            prod_units = sorted(units[row["chunk_id"]], key=lambda u: int(u["ordinal"]))
            for unit in prod_units:
                count = counter.count(serializer.serialize(int(unit["span_start"]), int(unit["span_end"])))
                token_total += 1
                token_equal += int(count == int(unit["token_count"]))
            v2 = v2_plans.get(chunk["chunk_id"])
            if v2 is not None and v2["status"] == "planned":
                v1_v2_compared += 1
                v1_spans = [[int(u["span_start"]), int(u["span_end"])] for u in prod_units]
                v1_v2_same_spans += int(v1_spans == [u[:2] for u in v2["units"]])
        elif plan is not None:
            v2 = v2_plans.get(chunk["chunk_id"])
            prod_failed_now_planned.append(
                {"production_reason": plan["reason"], "offline_v2_480": (v2 or {}).get("status"), "units": len((v2 or {}).get("units", []))}
            )
    result = {
        "backup": str(backup.name),
        "chunks": {
            "filings": len(per_filing),
            "filings_exact_match": sum(1 for f in per_filing if f["exact_match"]),
            "production_chunks": sum(f["production_chunks"] for f in per_filing),
            "identical_text_sha256": sum(f["identical_text_sha256"] for f in per_filing),
            "identical_embed_text_sha256": embed_equal,
            "per_filing": per_filing,
        },
        "tokenizer": {
            "production_units_recounted": token_total,
            "token_count_equal": token_equal,
        },
        "planner": {
            "chunks_compared_v1_vs_v2_at_480": v1_v2_compared,
            "identical_spans": v1_v2_same_spans,
            "production_v1_failures_on_reproduced_chunks": prod_failed_now_planned,
        },
    }
    write_json(EVIDENCE / "production_conformance.json", result)
    print(json.dumps({k: v for k, v in result["chunks"].items() if k != "per_filing"}))
    print(json.dumps(result["tokenizer"]), json.dumps({k: v for k, v in result["planner"].items()}))


if __name__ == "__main__":
    main()
