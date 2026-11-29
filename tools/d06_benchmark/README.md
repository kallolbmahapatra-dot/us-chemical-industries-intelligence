# D06 offline benchmark (2026-11-30)

Reproduces the evidence behind `docs/decisions/D06_BENCHMARK_DECISION_20261130.md`. Everything runs
offline and isolated: SEC is read with a generic research User-Agent at < 4 requests/s, Qdrant is a
local 1.20.2 server on loopback (collections `d06bench_*`; production names are refused), and the
only production input is the read-only logical backup of 2026-11-29 (revision 0017). Downloaded
filings, plans and Qdrant storage live in `$D06_CACHE` (default: the session scratchpad), never in
the repository.

## Environment

```bash
uv venv --python 3.13 "$D06_CACHE/venv"
VIRTUAL_ENV="$D06_CACHE/venv" uv pip install -e ".[tokenizer]" numpy
# local Qdrant 1.20.2 (musl build; the gnu build needs glibc 2.43)
curl -sSL -o q.tgz https://github.com/qdrant/qdrant/releases/download/v1.20.2/qdrant-x86_64-unknown-linux-musl.tar.gz
tar -xzf q.tgz   # sha256 of the archive used: 7c3e956b97830a9faa6391540330380c2fa4aa2f92df99bd8d1880a703b922af
QDRANT__STORAGE__STORAGE_PATH="$D06_CACHE/qdrant_storage" QDRANT__SERVICE__HTTP_PORT=16333 \
  QDRANT__SERVICE__HOST=127.0.0.1 QDRANT__TELEMETRY_DISABLED=true ./qdrant &
```

## Steps (run from `tools/d06_benchmark/`)

| Step | Command | Output (evidence dir `docs/verification/capstone_20261130/d06_benchmark/`) |
|---|---|---|
| 1 | `python select_corpus.py 24` | `corpus_selection.json`: the 18 filings of `c2_v1_e1` + 24 approved-universe issuers |
| 2 | `python header_names.py` | adds SEC filing-header conformed names (production's chunk context) |
| 3 | `python build_corpus.py` | `corpus_manifest.json` (sha256 per document); `$D06_CACHE/chunks.jsonl` |
| 4 | `python plan_budgets.py` | `planning_results.json` (budgets 256..511, planner v2) |
| 5 | `python verify_production_conformance.py <backup_dir>` | `production_conformance.json` |
| 6 | `python production_rank_evidence.py <backup_dir>` | `production_rank_evidence.json` |
| 7 | `python lexical_eval.py` | `dev_annotations.json`, `lexical_results.json` |
| 8 | `python qdrant_bench.py 480` (also 511, 384) | `capacity_<budget>.json` |

`<backup_dir>` is the output of `tools/supabase_logical_backup.py export` (read-only).

## What could not be run here

The dense side (BGE vectors) was not measured. The pinned model weights
(`BAAI/bge-small-en-v1.5`, revision `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`, `onnx/model.onnx`
LFS sha256 `828e1496d7fabb79cfa4dcd84fa38625c0d3d21da474a00f08db0f559940cf35`) are served from the
Hugging Face CDN host `us.aws.cdn.hf.co`, which this environment's egress policy refuses, and the IIT
embedding service is not reachable from it. Weights from an unofficial mirror were not used. The
dense vectors in `qdrant_bench.py` are seeded placeholders and are used for storage and query cost
only. To complete the dense measurements, run the same corpus through the IIT embedding service (or
the pinned weights) and add a dense/hybrid evaluation over `dev_annotations.json`.
