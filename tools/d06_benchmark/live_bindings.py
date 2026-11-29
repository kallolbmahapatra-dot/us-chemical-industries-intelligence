"""Acceptance bindings for the 15-question live regression set (never used for selection).

Scope = the issuers of the verified filing-text citations of each question (an approximation of
the deployed scope); gold = the reproduced canonical chunks of the cited accession that contain a
verified excerpt (whitespace-insensitive; table rows without ``|``). Questions without filing-text
citations (policy refusal, insufficient evidence) are listed with no gold.
Writes ``live_bindings.json``."""

from __future__ import annotations

import json
import re

from common import CACHE, EVIDENCE, REPO, write_json


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("|", " ")).strip().lower()


def main() -> None:
    chunks = [json.loads(l) for l in (CACHE / "chunks.jsonl").open(encoding="utf-8")]
    live = json.loads((REPO / "docs/verification/closure_20261129/live_evaluation.json").read_text(encoding="utf-8"))
    instances = []
    for case in live["cases"]:
        cites = [c for c in case["citations"] if c.get("kind") == "chunk"]
        if not cites:
            continue
        gold = set()
        for cite in cites:
            excerpt = norm(cite["excerpt"])[:200]
            gold |= {c["chunk_id"] for c in chunks if c["accession"] == cite["accession"] and excerpt in norm(c["text"])}
        instances.append({"case_id": case["id"], "query": case["question"], "ciks": sorted({c["cik"] for c in cites}),
                          "gold_chunk_ids": sorted(gold), "verified_citations": len(cites)})
    write_json(EVIDENCE / "live_bindings.json", {"partition": "live regression (acceptance only)", "instances": instances})
    print(json.dumps({"instances": len(instances), "gold": sum(len(i["gold_chunk_ids"]) for i in instances)}))


if __name__ == "__main__":
    main()
