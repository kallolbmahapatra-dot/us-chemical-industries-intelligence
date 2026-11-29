"""Dense-unit planning of the benchmark corpus at several token budgets (planner v2, serializer v1,
pinned tokenizer). Uses the production ``TokenBudgetDenseUnitPlanner`` unchanged; a subclass only
records which split levels were used.

Writes ``planning_results.json`` (evidence) and ``$D06_CACHE/plans_<budget>.jsonl`` (units with
spans and token counts, used by the capacity step)."""

from __future__ import annotations

import collections
import json
import statistics
import sys
import time
from types import SimpleNamespace
from uuid import UUID

from common import CACHE, EVIDENCE, pinned_tokenizer, write_json

from cii.contracts.documents import ChunkText
from cii.ingestion import dense_units as du

BUDGETS = [int(b) for b in sys.argv[1:]] or [256, 320, 384, 448, 480, 500, 511]
SERVICE_LIMIT = 512
IIT_BATCH = 16  # cii.platform.models.embedding_batch.SERVICE_MAX_BATCH


class Instrumented(du.TokenBudgetDenseUnitPlanner):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.levels: collections.Counter[str] = collections.Counter()

    def _split(self, serializer):
        total = len(serializer.text)
        if self._fits(serializer, 0, total):
            self.levels["whole_chunk"] += 1
        return super()._split(serializer)

    def _fitting_atoms(self, serializer, atoms):
        for atom in atoms:
            self.levels[f"atom_{atom.kind}"] += 1
        return super()._fitting_atoms(serializer, atoms)

    def _split_further(self, serializer, span, levels):
        if levels:
            self.levels[f"fallback_level_{levels[0]}"] += 1
        return super()._split_further(serializer, span, levels)


def pct(values, q):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(q * (len(ordered) - 1) + 0.5))]


def main() -> None:
    counter = pinned_tokenizer()
    chunks = [json.loads(line) for line in (CACHE / "chunks.jsonl").open(encoding="utf-8")]
    filings = sorted({c["accession"] for c in chunks})
    whole_counts = counter.count_many([c["embed_text"] for c in chunks])
    results = {
        "tokenizer_id": counter.tokenizer_id,
        "planner_version": du.PLANNER_VERSION,
        "serializer_version": du.SERIALIZER_VERSION,
        "chunks": len(chunks),
        "filings": len(filings),
        "whole_chunk_tokens": {
            "p50": pct(whole_counts, 0.5),
            "p90": pct(whole_counts, 0.9),
            "p99": pct(whole_counts, 0.99),
            "max": max(whole_counts),
            "over_511": sum(1 for n in whole_counts if n > 511),
            "over_511_rate": round(sum(1 for n in whole_counts if n > 511) / len(chunks), 4),
        },
        "budgets": {},
    }
    for budget in BUDGETS:
        planner = Instrumented(counter, budget)
        started = time.monotonic()
        reasons: collections.Counter[str] = collections.Counter()
        units_per_chunk: list[int] = []
        unit_tokens: list[int] = []
        input_chars = 0
        by_filing_units: collections.Counter[str] = collections.Counter()
        with (CACHE / f"plans_{budget}.jsonl").open("w", encoding="utf-8") as out:
            for chunk in chunks:
                text = ChunkText(chunk_id=UUID(chunk["chunk_id"]), text=chunk["text"], embed_text=chunk["embed_text"])
                plan = planner._compute(SimpleNamespace(chunk_id=text.chunk_id), text)
                reasons[plan.reason.value] += 1
                if plan.status != "planned":
                    out.write(json.dumps({"chunk_id": chunk["chunk_id"], "status": plan.status, "reason": plan.reason.value}) + "\n")
                    continue
                units_per_chunk.append(len(plan.units))
                by_filing_units[chunk["accession"]] += len(plan.units)
                for unit in plan.units:
                    unit_tokens.append(unit.token_count)
                    input_chars += len(unit.input_text)
                out.write(
                    json.dumps(
                        {
                            "chunk_id": chunk["chunk_id"],
                            "status": plan.status,
                            "units": [[u.span_start, u.span_end, u.token_count] for u in plan.units],
                        }
                    )
                    + "\n"
                )
        seconds = time.monotonic() - started
        planned = len(units_per_chunk)
        total_units = sum(units_per_chunk)
        per_filing = [by_filing_units[a] for a in filings]
        results["budgets"][str(budget)] = {
            "safety_margin_tokens": SERVICE_LIMIT - budget,
            "planned_chunks": planned,
            "unprocessable_chunks": len(chunks) - planned,
            "reasons": dict(reasons),
            "whole_chunk_preserved": sum(1 for n in units_per_chunk if n == 1),
            "whole_chunk_preserved_rate": round(sum(1 for n in units_per_chunk if n == 1) / len(chunks), 4),
            "split_chunks": sum(1 for n in units_per_chunk if n > 1),
            "dense_units": total_units,
            "units_per_chunk_mean": round(total_units / planned, 3) if planned else None,
            "units_per_chunk_p95": pct(units_per_chunk, 0.95),
            "units_per_chunk_max": max(units_per_chunk) if units_per_chunk else None,
            "unit_tokens_p50": pct(unit_tokens, 0.5),
            "unit_tokens_p95": pct(unit_tokens, 0.95),
            "unit_tokens_max": max(unit_tokens) if unit_tokens else None,
            "max_tokens_within_service_limit": (max(unit_tokens) if unit_tokens else 0) < SERVICE_LIMIT,
            "split_levels": dict(planner.levels),
            "embedding_inputs": total_units,
            "embedding_requests_at_batch_16": -(-total_units // IIT_BATCH),
            "embedding_input_chars": input_chars,
            "units_per_filing_mean": round(statistics.mean(per_filing), 1),
            "units_per_filing_max": max(per_filing),
            "planning_seconds": round(seconds, 1),
        }
        print(json.dumps({"budget": budget, **{k: results["budgets"][str(budget)][k] for k in ("dense_units", "whole_chunk_preserved_rate", "unprocessable_chunks", "unit_tokens_max")}}), flush=True)
    write_json(EVIDENCE / "planning_results.json", results)


if __name__ == "__main__":
    main()
