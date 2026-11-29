"""Embed every planned dense unit of a budget with the local pinned model.

Each unit's input is re-serialized exactly as the planner does (``DenseSerializerV1.serialize``)
and its SHA-256 recorded. Writes ``$D06_CACHE/vectors_<budget>.npy`` (float32, L2-normalized) and
``$D06_CACHE/units_<budget>.jsonl`` (chunk_id, ordinal, token_count, input_sha256) in row order.
Usage: ``python embed_corpus.py 480 [384 511 ...]``."""

from __future__ import annotations

import hashlib
import json
import sys
import time
from uuid import UUID

import numpy as np
from common import CACHE
from embed import LocalBge

from cii.contracts.documents import ChunkText
from cii.ingestion.dense_units import DenseSerializerV1


def main() -> None:
    chunks = {json.loads(l)["chunk_id"]: json.loads(l) for l in (CACHE / "chunks.jsonl").open(encoding="utf-8")}
    args = sys.argv[1:]
    only: set[str] | None = None
    if "--dev-filings-only" in args:  # budget comparison runs on the dev bindings only
        args.remove("--dev-filings-only")
        from common import EVIDENCE

        dev = json.loads((EVIDENCE / "dev_annotations.json").read_text(encoding="utf-8"))
        only = {acc for inst in dev["instances"] for acc in inst["accessions"]}
    model = LocalBge()
    for budget in args:
        inputs, rows = [], []
        for line in (CACHE / f"plans_{budget}.jsonl").open(encoding="utf-8"):
            plan = json.loads(line)
            if plan["status"] != "planned":
                continue
            c = chunks[plan["chunk_id"]]
            if only is not None and c["accession"] not in only:
                continue
            serializer = DenseSerializerV1(ChunkText(chunk_id=UUID(c["chunk_id"]), text=c["text"], embed_text=c["embed_text"]))
            for ordinal, (start, end, tokens) in enumerate(plan["units"]):
                text = serializer.serialize(start, end)
                inputs.append(text)
                rows.append({"chunk_id": c["chunk_id"], "ordinal": ordinal, "token_count": tokens,
                             "input_sha256": hashlib.sha256(text.encode()).hexdigest()})
        started = time.monotonic()
        vectors = model.embed(inputs)
        seconds = time.monotonic() - started
        np.save(CACHE / f"vectors_{budget}.npy", vectors)
        with (CACHE / f"units_{budget}.jsonl").open("w", encoding="utf-8") as out:
            for row in rows:
                out.write(json.dumps(row) + "\n")
        print(json.dumps({"budget": int(budget), "units": len(rows), "seconds": round(seconds, 1),
                          "inputs_per_second": round(len(rows) / seconds, 1)}), flush=True)


if __name__ == "__main__":
    main()
